"""Сервис, собранный ``host.container``, против настоящего PostgreSQL; Википедия — синтетическая mini-wiki.

Критерии приёмки задания проверяются SQL: страницы сохранены со всеми полями (AC-2), дублей нет (AC-3),
``max_pages`` (AC-6), глубина (AC-5, по отчёту: в таблице нет колонки глубины), повторный запуск ничего
не качает (AC-7).
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

import psycopg
import pytest
from mini_wiki import MiniWiki, url
from wse_common.db import make_conninfo
from wse_crawler.domain.errors import RobotsUnavailableError
from wse_crawler.domain.report import CrawlReport, SkipReason
from wse_crawler.host.container import build_container
from wse_crawler.host.settings import SERVICE_NAME, CrawlerSettings
from wse_pages_migrations.discovery import discover
from wse_pages_migrations.runner import MigrationRunner
from wse_settings import load_settings
from wse_settings.sections import PostgresSettings

CONFIG_DIR = Path(__file__).parents[4] / "config"


@pytest.fixture
async def settings(pg_database: PostgresSettings) -> CrawlerSettings:
    await MigrationRunner(make_conninfo(pg_database, application_name="wse-tests"), discover(), lock_timeout_s=5).up()
    base = load_settings(SERVICE_NAME, CrawlerSettings, config_dir=CONFIG_DIR).settings
    fast_http = base.http.model_copy(update={"rate_limit_rps": 20.0, "backoff_base_s": 0.1, "max_backoff_s": 1.0})
    crawl = base.crawl.model_copy(update={"seed_url": url("Root"), "max_pages": 12})
    return base.model_copy(update={"postgres": pg_database, "http": fast_http, "crawl": crawl})


def site() -> MiniWiki:
    wiki = MiniWiki().tree("Root", fanout=4, depth=3)  # 85 страниц, глубже max_depth
    wiki.pages["Root"] = wiki.pages["Root"].replace("</p>", f'<a href="{url("Root.1_alias")}">alias</a></p>')
    return wiki.alias("Root.1_alias", "Root.1")


async def run(settings: CrawlerSettings, wiki: MiniWiki) -> CrawlReport:
    async with build_container(settings, transport=wiki.transport()) as container:
        return await container.crawler.crawl(settings.crawl.seed_url)


def sql(settings: CrawlerSettings, query: str) -> list[tuple[object, ...]]:
    with psycopg.connect(make_conninfo(settings.postgres, application_name="wse-tests")) as conn:
        return conn.execute(query).fetchall()


async def test_crawl_stores_pages_within_limits_without_duplicates(settings: CrawlerSettings) -> None:
    started = datetime.now(UTC).replace(tzinfo=None)
    report = await run(settings, site())

    assert sql(settings, "SELECT count(*) FROM pages") == [(12,)]
    assert sql(settings, "SELECT url FROM pages GROUP BY url HAVING count(*) > 1") == []
    assert sql(
        settings,
        "SELECT count(*) FROM pages WHERE title IS NULL OR html = '' OR status IS NULL OR created_at IS NULL",
    ) == [(0,)]
    assert sql(settings, "SELECT DISTINCT status FROM pages") == [(200,)]
    ((oldest, newest),) = sql(settings, "SELECT min(created_at), max(created_at) FROM pages")
    assert isinstance(oldest, datetime) and isinstance(newest, datetime)
    assert started - timedelta(seconds=5) <= oldest <= newest <= datetime.now(UTC).replace(tzinfo=None)  # UTC
    assert report.max_depth_seen <= 2
    assert report.skipped[SkipReason.DUPLICATE] == 1  # вики-редирект Root.1_alias -> Root.1
    assert sql(settings, "SELECT title FROM pages WHERE url = 'https://en.wikipedia.org/wiki/Root.1'") == [("Root.1",)]


async def test_rerun_downloads_nothing_and_adds_no_rows(settings: CrawlerSettings) -> None:
    wiki = site()
    first = await run(settings, wiki)
    before = sql(settings, "SELECT id, url FROM pages ORDER BY id")
    wiki.requests.clear()

    report = await run(settings, wiki)

    assert wiki.requests == []
    assert report.saved == []
    assert sql(settings, "SELECT id, url FROM pages ORDER BY id") == before
    # каждая сохранённая страница восстанавливается из PostgreSQL с той глубиной, что была в первом запуске
    assert {(p.url, p.depth) for p in report.restored} == {(p.url, p.depth) for p in first.saved}


async def test_run_after_a_smaller_run_resumes_up_to_the_limit(settings: CrawlerSettings) -> None:
    """Запуск с ``max_pages = 5``, затем с полным лимитом: сохранённые страницы повторно не запрашиваются, их ссылки
    берутся из PostgreSQL, а второй запуск дополняет таблицу до лимита. Тот же путь, что и у прерванного запуска
    (каждая страница коммитится отдельно), но без самого прерывания."""
    wiki = site()
    small = settings.model_copy(update={"crawl": settings.crawl.model_copy(update={"max_pages": 5})})
    await run(small, wiki)
    first = {row[0] for row in sql(settings, "SELECT url FROM pages")}
    wiki.requests.clear()

    report = await run(settings, wiki)

    assert first.isdisjoint(wiki.requests)
    assert sql(settings, "SELECT count(*) FROM pages") == [(12,)]
    assert {p.url for p in report.restored} >= first


async def test_robots_txt_server_error_stops_before_crawling(settings: CrawlerSettings) -> None:
    wiki = site()
    wiki.robots_status = 503

    with pytest.raises(RobotsUnavailableError):
        await run(settings, wiki)

    assert wiki.requests == []
    assert sql(settings, "SELECT count(*) FROM pages") == [(0,)]

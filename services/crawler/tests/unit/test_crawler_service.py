"""BFS-обход на фейках: лимиты (AC-5, AC-6), без циклов (AC-4), без дублей (AC-3), возобновление и повтор (AC-7)."""

from __future__ import annotations

import asyncio
from collections import Counter

import pytest
from mini_wiki import DenyRobots, FakeFetcher, InMemoryPageDao, MiniWiki, NoTransaction, article_html, url
from wse_crawler.business.crawl.crawler_service import WikiCrawlerService
from wse_crawler.business.crawl.url_normalizer import UrlNormalizer
from wse_crawler.domain.errors import InvalidSeedError
from wse_crawler.domain.page import CrawlLimits, Page
from wse_crawler.domain.report import CrawlReport, SkipReason
from wse_crawler.integration.wikipedia.robots import AllowAllRobots

NAMESPACES = ["Special", "File", "Category", "Wikipedia", "Talk", "Help"]


def service(
    fetcher: FakeFetcher,
    dao: InMemoryPageDao,
    *,
    max_depth: int = 2,
    max_pages: int = 100,
    concurrency: int = 1,
    robots: AllowAllRobots | DenyRobots | None = None,
) -> WikiCrawlerService:
    return WikiCrawlerService(
        fetcher=fetcher,
        robots=robots or AllowAllRobots(),
        pages=dao,
        uow=NoTransaction(),
        normalizer=UrlNormalizer("en.wikipedia.org", NAMESPACES),
        limits=CrawlLimits(max_depth=max_depth, max_pages=max_pages, concurrency=concurrency),
        content_selector="#mw-content-text",
    )


async def crawl(
    wiki: MiniWiki, dao: InMemoryPageDao | None = None, *, max_depth: int = 2, max_pages: int = 100
) -> tuple[CrawlReport, InMemoryPageDao]:
    dao = dao or InMemoryPageDao()
    report = await service(FakeFetcher(wiki), dao, max_depth=max_depth, max_pages=max_pages).crawl(url("Root"))
    return report, dao


def depths(report: CrawlReport) -> dict[str, int]:
    return {p.url.rsplit("/", 1)[1]: p.depth for p in (*report.saved, *report.restored)}


async def test_max_pages_is_exact_and_no_extra_requests() -> None:
    wiki = MiniWiki().tree("Root", fanout=5, depth=2)  # 1 + 5 + 25 = 31 страница

    report, dao = await crawl(wiki, max_pages=10)

    assert len(dao.rows) == 10
    assert report.requests == 10  # бюджет резервируется до запроса, ничего не скачивается впустую
    assert report.skipped[SkipReason.LIMIT] > 0


async def test_bfs_order_root_then_level_one_then_level_two() -> None:
    wiki = MiniWiki().tree("Root", fanout=3, depth=2)

    report, _ = await crawl(wiki, max_pages=6)

    assert [p.url.rsplit("/", 1)[1] for p in report.saved] == [
        "Root",
        "Root.1",
        "Root.2",
        "Root.3",
        "Root.1.1",
        "Root.1.2",
    ]


async def test_max_depth_pages_are_stored_but_their_links_not_followed() -> None:
    wiki = MiniWiki().article("Root", "A").article("A", "B").article("B", "C").article("C", "D")

    report, dao = await crawl(wiki, max_depth=2)

    assert depths(report) == {"Root": 0, "A": 1, "B": 2}
    assert url("C") not in wiki.requests
    assert report.max_depth_seen == 2
    assert set(dao.rows) == {url("Root"), url("A"), url("B")}


async def test_depth_zero_stores_only_the_seed() -> None:
    wiki = MiniWiki().tree("Root", fanout=3, depth=1)

    _, dao = await crawl(wiki, max_depth=0)

    assert set(dao.rows) == {url("Root")}


async def test_cycles_and_self_links_do_not_loop() -> None:
    wiki = MiniWiki().article("Root", "Root", "A", "B").article("A", "Root", "B", "A").article("B", "A", "Root")

    report, dao = await crawl(wiki, max_depth=10)

    assert set(dao.rows) == {url("Root"), url("A"), url("B")}
    assert Counter(wiki.requests) == {url("Root"): 1, url("A"): 1, url("B"): 1}
    assert report.saved and not report.skipped[SkipReason.DUPLICATE]


async def test_wiki_redirect_is_stored_once_under_canonical_url() -> None:
    wiki = MiniWiki().article("Root", "Elastic_NV", "Elastic_(company)").article("Elastic_(company)", "X").article("X")
    wiki.alias("Elastic_NV", "Elastic_(company)")

    report, dao = await crawl(wiki, max_pages=3)

    assert set(dao.rows) == {url("Root"), url("Elastic_(company)"), url("X")}
    assert dao.rows[url("Elastic_(company)")].title == "Elastic (company)"
    # канонический URL занят через алиас: второй раз он не скачивается
    assert wiki.requests.count(url("Elastic_(company)")) == 0
    assert report.skipped[SkipReason.DUPLICATE] == 1


async def test_http_redirect_is_followed_and_stored_under_target() -> None:
    wiki = MiniWiki().article("Root", "elasticsearch_lower").article("Target")
    wiki.http_redirects["Elasticsearch_lower"] = "Target"  # нормализатор делает первую букву заглавной

    _, dao = await crawl(wiki)

    assert set(dao.rows) == {url("Root"), url("Target")}


async def test_failed_download_gives_its_slot_to_the_next_url() -> None:
    wiki = MiniWiki().article("Root", "Missing", "A", "B", "C").article("A").article("B").article("C")

    report, dao = await crawl(wiki, max_pages=3)

    assert set(dao.rows) == {url("Root"), url("A"), url("B")}
    assert report.skipped[SkipReason.HTTP_ERROR] == 1
    assert report.skipped[SkipReason.LIMIT] == 1  # C


async def test_only_article_links_from_content_are_followed() -> None:
    wiki = MiniWiki().article("Root", "A", "Talk:A", "Help:Contents", "User_talk:Bob")

    report, _ = await crawl(wiki)

    requested = set(wiki.requests)
    assert requested == {url("Root"), url("A")}  # nav (Main_Page, Special:Random), футер, File:, Category: — никогда
    assert report.filtered_links > 0


async def test_robots_disallowed_url_is_not_requested() -> None:
    wiki = MiniWiki().article("Root", "Secret", "A").article("Secret").article("A")
    robots = DenyRobots(lambda u: u.endswith("/Secret"))
    dao = InMemoryPageDao()

    report = await service(FakeFetcher(wiki), dao, robots=robots).crawl(url("Root"))

    assert url("Secret") not in wiki.requests
    assert report.skipped[SkipReason.ROBOTS] == 1


@pytest.mark.parametrize("concurrency", [2, 4, 8])
async def test_concurrency_never_exceeds_budget_and_gives_the_same_pages(concurrency: int) -> None:
    wiki = MiniWiki().tree("Root", fanout=6, depth=2)  # 43 страницы
    sequential, _ = await crawl(MiniWiki().tree("Root", fanout=6, depth=2), max_pages=20)

    dao = InMemoryPageDao()
    report = await service(
        FakeFetcher(wiki, max_delay_s=0.003, seed=concurrency), dao, max_pages=20, concurrency=concurrency
    ).crawl(url("Root"))

    assert len(dao.rows) == 20
    assert report.requests == 20
    assert set(dao.rows) == {p.url for p in sequential.saved}


async def test_resumed_crawl_downloads_only_new_pages_and_matches_a_single_run() -> None:
    single, _ = await crawl(MiniWiki().tree("Root", fanout=4, depth=2), max_pages=15)
    wiki = MiniWiki().tree("Root", fanout=4, depth=2)
    dao = InMemoryPageDao()
    await crawl(wiki, dao, max_pages=6)  # "прерван" после 6 страниц
    first_requests = set(wiki.requests)
    wiki.requests.clear()

    report, _ = await crawl(wiki, dao, max_pages=15)

    assert set(wiki.requests).isdisjoint(first_requests)  # сохранённые страницы повторно не скачиваются
    assert len(report.restored) == 6
    assert len(dao.rows) == 15
    assert set(dao.rows) == {p.url for p in single.saved}
    assert depths(report) == depths(single)  # глубина пересчитывается по сохранённому HTML


async def test_rerun_after_complete_crawl_makes_no_requests() -> None:
    wiki = MiniWiki().tree("Root", fanout=4, depth=2)
    dao = InMemoryPageDao()
    first, _ = await crawl(wiki, dao, max_pages=10)
    wiki.requests.clear()

    report, _ = await crawl(wiki, dao, max_pages=10)

    assert wiki.requests == []
    assert report.saved == []
    assert len(dao.rows) == 10
    # бюджет исчерпан с самого начала, но каждая сохранённая страница восстанавливается с глубиной первого запуска
    assert {p.url for p in report.restored} == set(dao.rows)
    assert depths(report) == depths(first)


async def test_rerun_of_a_small_complete_site_reads_storage_only() -> None:
    wiki = MiniWiki().article("Root", "A").article("A", "B").article("B")
    dao = InMemoryPageDao()
    await crawl(wiki, dao)
    wiki.requests.clear()

    report, _ = await crawl(wiki, dao)

    assert wiki.requests == []
    assert depths(report) == {"Root": 0, "A": 1, "B": 2}


async def test_resume_through_an_alias_reads_the_alias_from_stored_html_without_a_request() -> None:
    """Решение владельца D23 (после QA): сохранённая страница несёт "Redirected from <alias>", поэтому при возобновлении
    алиас разрешается из PostgreSQL; сохранённая страница даёт свои ссылки, без запроса и без новой строки."""
    wiki = MiniWiki().article("Root", "Alias", "Z").article("Target", "Deep").article("Z").article("Deep")
    wiki.alias("Alias", "Target")
    dao = InMemoryPageDao()
    await crawl(wiki, dao, max_pages=2)  # Root + Target (через алиас)
    wiki.requests.clear()

    report, _ = await crawl(wiki, dao, max_pages=10)

    assert url("Alias") not in wiki.requests
    assert url("Target") not in wiki.requests
    assert set(dao.rows) == {url("Root"), url("Target"), url("Z"), url("Deep")}
    assert depths(report) == {"Root": 0, "Target": 1, "Z": 1, "Deep": 2}


async def test_rerun_with_pages_stored_through_aliases_restores_all_of_them_with_their_depths() -> None:
    """Находка QA go 1: страницы, достигнутые только через вики-редирект, пропадали из отчёта повторного запуска,
    а их ссылки давали другим страницам неверную глубину."""
    wiki = MiniWiki().article("Root", "Alias", "B").article("Target", "C").article("B", "C2").article("C").article("C2")
    wiki.alias("Alias", "Target")
    dao = InMemoryPageDao()
    first, _ = await crawl(wiki, dao, max_pages=5)
    wiki.requests.clear()

    report, _ = await crawl(wiki, dao, max_pages=5)

    assert wiki.requests == []
    assert {p.url for p in report.restored} == set(dao.rows) == {p.url for p in first.saved}
    assert depths(report) == depths(first) == {"Root": 0, "Target": 1, "B": 1, "C": 2, "C2": 2}


async def test_seed_must_be_an_article_on_the_allowed_host() -> None:
    with pytest.raises(InvalidSeedError):
        await service(FakeFetcher(MiniWiki()), InMemoryPageDao()).crawl("https://de.wikipedia.org/wiki/Elasticsearch")


async def test_alias_with_a_non_article_canonical_is_not_stored() -> None:
    wiki = MiniWiki().article("Root", "Shortcut", "A").article("A")
    wiki.pages["Shortcut"] = article_html("Test pages", [], canonical="Category:Test_pages")

    report, dao = await crawl(wiki)

    assert set(dao.rows) == {url("Root"), url("A")}
    assert report.skipped[SkipReason.NOT_ARTICLE] == 1


@pytest.mark.parametrize("concurrency", [2, 4, 8])
async def test_concurrency_with_aliases_and_failures_keeps_budget_and_uniqueness(concurrency: int) -> None:
    def site() -> MiniWiki:
        wiki = MiniWiki().tree("Root", fanout=5, depth=2)
        wiki.article("Root", *[f"Root.{i}" for i in range(1, 6)], "Root.1_alias", "Missing", "Root.2.3_alias")
        wiki.alias("Root.1_alias", "Root.1").alias("Root.2.3_alias", "Root.2.3")
        return wiki

    dao = InMemoryPageDao()
    report = await service(
        FakeFetcher(site(), max_delay_s=0.003, seed=concurrency), dao, max_pages=15, concurrency=concurrency
    ).crawl(url("Root"))

    assert len(dao.rows) == 15
    assert len(report.saved) == 15  # каждая сохранённая страница — отдельная строка: ни один алиас не дал второй копии
    assert not any(u.endswith("_alias") for u in dao.rows)
    assert report.skipped[SkipReason.HTTP_ERROR] == 1


class CancellingDao(InMemoryPageDao):
    """Отменяет задачу обхода сразу после ``limit``-й вставки: настоящее прерывание посреди уровня."""

    def __init__(self, limit: int) -> None:
        super().__init__()
        self.limit = limit
        self.task: asyncio.Task[CrawlReport] | None = None

    async def insert(self, page: Page) -> bool:
        inserted = await super().insert(page)
        if len(self.rows) == self.limit and self.task is not None:
            self.task.cancel()
        return inserted


@pytest.mark.parametrize("concurrency", [1, 4])
async def test_crawl_cancelled_mid_level_resumes_to_the_same_result(concurrency: int) -> None:
    single, _ = await crawl(MiniWiki().tree("Root", fanout=4, depth=2), max_pages=15)
    wiki = MiniWiki().tree("Root", fanout=4, depth=2)
    dao = CancellingDao(limit=3)  # Root + 2 из 4 страниц первого уровня
    dao.task = asyncio.create_task(
        service(FakeFetcher(wiki, max_delay_s=0.002), dao, max_pages=15, concurrency=concurrency).crawl(url("Root"))
    )
    with pytest.raises(asyncio.CancelledError):
        await dao.task
    stored = set(dao.rows)
    wiki.requests.clear()

    resumed = InMemoryPageDao()
    resumed.rows = dict(dao.rows)
    report, _ = await crawl(wiki, resumed, max_pages=15)

    assert 3 <= len(stored) < 15
    assert set(wiki.requests).isdisjoint(stored)
    assert set(resumed.rows) == {p.url for p in single.saved}
    assert depths(report) == depths(single)

"""Composition root: единственное место, которое знает реализации и связывает их (architecture.md §4, host).

Время жизни: один пул PostgreSQL и один HTTP-клиент на запуск; оба закрываются при выходе из контекста — обычное
завершение, ошибка или Ctrl+C (отмена).
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import AsyncExitStack, asynccontextmanager
from dataclasses import dataclass
from urllib.parse import urlunsplit

import httpx
from wse_common.db import DbExecutor

from wse_crawler.business.crawl.crawler_service import WikiCrawlerService
from wse_crawler.business.crawl.url_normalizer import UrlNormalizer
from wse_crawler.data_access.postgres.page_dao import PgPageDao
from wse_crawler.domain.page import CrawlLimits
from wse_crawler.host.settings import CrawlerSettings
from wse_crawler.integration.abstractions import RobotsPolicy
from wse_crawler.integration.wikipedia.fetcher import FetchOptions, HttpPageFetcher
from wse_crawler.integration.wikipedia.rate_limiter import RateLimiter
from wse_crawler.integration.wikipedia.robots import AllowAllRobots, ProtegoRobotsPolicy

APPLICATION_NAME = "wse-crawler"


@dataclass(frozen=True, slots=True)
class Container:
    crawler: WikiCrawlerService
    pages: PgPageDao


def user_agent(configured: str) -> str:
    """Политика User-Agent Wikimedia: ``<client>/<version> (<contact>) <library>/<version>``."""
    return f"{configured} httpx/{httpx.__version__}"


@asynccontextmanager
async def build_container(
    settings: CrawlerSettings, *, transport: httpx.AsyncBaseTransport | None = None
) -> AsyncIterator[Container]:
    """``transport`` подменяет сеть в тестах (``httpx.MockTransport``); в production ничего не передаётся."""
    http = settings.http
    async with AsyncExitStack() as stack:
        executor = await DbExecutor.open(settings.postgres, application_name=APPLICATION_NAME)  # warmup: PG доступен
        stack.push_async_callback(executor.close)
        agent = user_agent(http.user_agent)
        client = await stack.enter_async_context(
            httpx.AsyncClient(
                headers={"User-Agent": agent},
                timeout=httpx.Timeout(http.request_timeout_s),
                limits=httpx.Limits(max_connections=http.concurrency, max_keepalive_connections=http.concurrency),
                follow_redirects=True,  # только robots.txt; редиректы страниц fetcher проходит по одному шагу
                max_redirects=http.max_redirects,
                transport=transport,
            )
        )
        robots: RobotsPolicy = AllowAllRobots()
        if http.respect_robots:
            robots_url = urlunsplit(("https", settings.crawl.allowed_host, "/robots.txt", "", ""))
            robots = await ProtegoRobotsPolicy.load(client, robots_url, agent)  # warmup: упасть до начала обхода
        fetcher = HttpPageFetcher(
            client,
            RateLimiter(http.rate_limit_rps),
            robots,
            FetchOptions(
                allowed_host=settings.crawl.allowed_host,
                max_retries=http.max_retries,
                backoff_base_s=http.backoff_base_s,
                max_backoff_s=http.max_backoff_s,
                max_html_bytes=http.max_html_bytes,
                max_redirects=http.max_redirects,
            ),
        )
        pages = PgPageDao(executor)
        crawler = WikiCrawlerService(
            fetcher=fetcher,
            robots=robots,
            pages=pages,
            uow=executor,
            normalizer=UrlNormalizer(settings.crawl.allowed_host, settings.crawl.excluded_namespaces),
            limits=CrawlLimits(
                max_depth=settings.crawl.max_depth, max_pages=settings.crawl.max_pages, concurrency=http.concurrency
            ),
            content_selector=settings.crawl.content_selector,
        )
        yield Container(crawler=crawler, pages=pages)

"""Поуровневый BFS по статьям Википедии (анализ D-go1-4, D-go1-6, D-go1-7).

- Фронтир: по одному уровню за раз; следующий уровень строится из ссылок текущего **в порядке уровня**, поэтому
  набор страниц не зависит от того, какой воркер закончил первым (только от сбоев и вики-редиректов).
- Бюджет страниц: скачивание начинается, только пока ``stored + in flight < max_pages``; неудачное скачивание отдаёт
  свой слот следующему URL. ``max_pages`` никогда не превышается, даже при ``concurrency > 1``.
- Дедупликация: ``seen`` (URL, уже поставленные в очередь) до запроса, ``claimed`` (уже обработанные канонические URL)
  после него. Википедия отдаёт вики-редирект с 200 по URL алиаса, поэтому дубль виден только по
  ``<link rel=canonical>``.
- Возобновление: страницы, уже лежащие в PostgreSQL, повторно не скачиваются — их ссылки берутся из сохранённого HTML,
  а глубина пересчитывается этим же BFS (в таблице нет колонки глубины, решение владельца D-go1-1 A). Страница,
  сохранённая через вики-редирект, находится и по алиасу: алиас читается из сохранённого HTML ("Redirected from"),
  так что алиас повторно не запрашивается (решение владельца после QA, D23).
- Каждая новая страница сохраняется в своей короткой транзакции: прерванный запуск оставляет согласованные данные
  и может быть возобновлён.
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass, field
from urllib.parse import quote

from wse_common.db.abstractions import UnitOfWork

from wse_crawler.business.crawl.page_parser import ParsedPage, parse_page
from wse_crawler.business.crawl.url_normalizer import UrlNormalizer
from wse_crawler.data_access.abstractions import PageDao
from wse_crawler.domain.errors import FetchError, InvalidSeedError
from wse_crawler.domain.page import CrawlLimits, Page
from wse_crawler.domain.report import CrawlReport, SkipReason, VisitedPage
from wse_crawler.integration.abstractions import PageFetcher, RobotsPolicy

_log = logging.getLogger(__name__)


class WikiCrawlerService:
    def __init__(
        self,
        *,
        fetcher: PageFetcher,
        robots: RobotsPolicy,
        pages: PageDao,
        uow: UnitOfWork,
        normalizer: UrlNormalizer,
        limits: CrawlLimits,
        content_selector: str,
    ) -> None:
        self._fetcher = fetcher
        self._robots = robots
        self._pages = pages
        self._uow = uow
        self._normalizer = normalizer
        self._limits = limits
        self._content_selector = content_selector

    async def crawl(self, seed: str) -> CrawlReport:
        seed_url = self._normalizer.normalize(seed)
        if seed_url is None:
            raise InvalidSeedError(f"seed {seed!r} is not an article URL on the allowed host")
        stored = await self._pages.list_urls()
        run = _Run(stored=stored, budget=_PageBudget(self._limits.max_pages, already_stored=len(stored)))
        run.aliases = await self._stored_aliases(stored)
        report = CrawlReport(seed=seed_url)
        extra = {"seed": seed_url, "already_stored": len(stored), "stored_aliases": len(run.aliases)}
        _log.info("crawl started", extra={**extra, **_limits(self._limits)})

        level, run.seen = [seed_url], {seed_url}
        for depth in range(self._limits.max_depth + 1):
            if not level:
                break
            if run.budget.exhausted:
                # Продолжаем обход: сохранённые страницы восстанавливаются (без сети), так что каждая глубина
                # пересчитывается и попадает в отчёт; новые URL отсекаются бюджетом без запроса.
                _log.info("page budget exhausted", extra={"depth": depth, "urls": len(level)})
            links = await self._visit_level(level, depth, run, report)
            level = self._next_level(links, run) if depth < self._limits.max_depth else []

        report.stored_total = await self._pages.count()
        _log.info("crawl finished", extra=report.summary())
        return report

    async def _visit_level(self, level: list[str], depth: int, run: _Run, report: CrawlReport) -> list[list[str]]:
        results: list[list[str]] = [[] for _ in level]
        queue = iter(enumerate(level))  # общая для воркеров; next() без await, поэтому два воркера не возьмут один URL

        async def worker() -> None:
            for index, url in queue:
                results[index] = await self._visit(url, depth, run, report)

        async with asyncio.TaskGroup() as group:
            for _ in range(min(self._limits.concurrency, len(level))):
                group.create_task(worker())
        _log.info("level done", extra={"depth": depth, "urls": len(level), "stored": run.budget.stored})
        return results

    @staticmethod
    def _next_level(links_by_page: list[list[str]], run: _Run) -> list[str]:
        level: list[str] = []
        for links in links_by_page:
            for link in links:
                if link not in run.seen:
                    run.seen.add(link)
                    level.append(link)
        return level

    async def _visit(self, url: str, depth: int, run: _Run, report: CrawlReport) -> list[str]:
        if url in run.claimed:  # уже обработан как канонический URL алиаса: второго запроса нет
            return _skip(report, url, depth, SkipReason.DUPLICATE, level=logging.DEBUG)
        if (stored_url := url if url in run.stored else run.aliases.get(url)) is not None:
            return await self._restore(stored_url, depth, run, report, requested=url)
        if not self._robots.allowed(url):
            return _skip(report, url, depth, SkipReason.ROBOTS)
        if not await run.budget.reserve():
            return _skip(report, url, depth, SkipReason.LIMIT, level=logging.DEBUG)
        outcome = _Outcome()
        try:
            if url in run.claimed:  # занят другим воркером, пока этот ждал слот
                return _skip(report, url, depth, SkipReason.DUPLICATE, level=logging.DEBUG)
            return await self._download(url, depth, run, report, outcome)
        finally:
            await run.budget.release(saved=outcome.saved)

    async def _download(self, url: str, depth: int, run: _Run, report: CrawlReport, outcome: _Outcome) -> list[str]:
        """Скачать, дедуплицировать по каноническому URL, сохранить. Вызывается с зарезервированным слотом бюджета."""
        report.requests += 1
        try:
            fetched = await self._fetcher.fetch(url)
        except FetchError as exc:
            return _skip(report, url, depth, exc.reason, detail=exc.detail, level=logging.WARNING)

        parsed = parse_page(fetched.html, self._content_selector)
        canonical = self._canonical(parsed, fetched.final_url)
        if canonical is None:
            return _skip(report, url, depth, SkipReason.NOT_ARTICLE, detail=f"final url {fetched.final_url}")
        run.seen.add(canonical)
        if canonical in run.claimed:
            return _skip(report, url, depth, SkipReason.DUPLICATE, detail=f"canonical {canonical}")
        run.claimed.add(canonical)

        if canonical not in run.stored:
            page = Page(url=canonical, title=parsed.title, html=fetched.html, status=fetched.status)
            async with self._uow.transaction():
                outcome.saved = await self._pages.insert(page)
        visited = VisitedPage(url=canonical, depth=depth, title=parsed.title)
        if outcome.saved:
            run.stored.add(canonical)
            report.saved.append(visited)
            _log.info("page saved", extra={"url": canonical, "depth": depth, "status": fetched.status})
        else:  # алиас страницы из прошлого (resume) или параллельного запуска: строки нет, ссылки учитываются
            report.restored.append(visited)
            _log.info("page already stored", extra={"url": canonical, "requested": url, "depth": depth})
        return self._links(parsed, fetched.final_url, canonical, depth, report)

    async def _restore(self, url: str, depth: int, run: _Run, report: CrawlReport, *, requested: str) -> list[str]:
        """Страница из прошлого запуска, достигнутая по своему URL или по алиасу, известному из сохранённого HTML
        (``requested``): ссылки берутся из PostgreSQL, запроса к Википедии нет."""
        if requested != url:
            run.seen.add(url)
            if url in run.claimed:
                return _skip(
                    report, requested, depth, SkipReason.DUPLICATE, detail=f"canonical {url}", level=logging.DEBUG
                )
        run.claimed.add(url)
        html = await self._pages.get_html(url)
        if html is None:  # удалена после list_urls(); перекачивать её в этом запуске не наша задача
            _log.warning("stored page disappeared", extra={"url": url, "depth": depth})
            return []
        parsed = parse_page(html, self._content_selector)
        report.restored.append(VisitedPage(url=url, depth=depth, title=parsed.title))
        _log.info("page restored from storage", extra={"url": url, "depth": depth})
        return self._links(parsed, url, url, depth, report)

    async def _stored_aliases(self, stored: set[str]) -> dict[str, str]:
        """URL алиаса -> сохранённый канонический URL, по метке "Redirected from" в сохранённом HTML.

        Читает все сохранённые страницы один раз при старте; для лимитов курса этого хватает, полномасштабный crawler
        хранил бы алиас в отдельной таблице (README crawler, "что ломается в масштабе веба").
        """
        aliases: dict[str, str] = {}
        for url in sorted(stored):
            html = await self._pages.get_html(url)
            alias_title = parse_page(html, self._content_selector).redirected_from if html else None
            alias = self._normalizer.normalize(f"/wiki/{quote(alias_title)}", url) if alias_title else None
            if alias is not None and alias != url and alias not in stored:
                aliases[alias] = url
        return aliases

    def _canonical(self, parsed: ParsedPage, final_url: str) -> str | None:
        """Решает собственная canonical-ссылка страницы; только страница без неё откатывается на итоговый URL.

        Canonical вне статей (``Category:``, ``File:`` за алиасом ``Image:``, другой хост) означает, что страница
        не статья: ``None`` -> пропуск как ``not_article``, под URL алиаса она никогда не сохраняется.
        """
        if parsed.canonical_href:
            return self._normalizer.normalize(parsed.canonical_href, final_url)
        return self._normalizer.normalize(final_url)

    def _links(self, parsed: ParsedPage, base_url: str, own_url: str, depth: int, report: CrawlReport) -> list[str]:
        if depth >= self._limits.max_depth:
            return []  # страницы на максимальной глубине сохраняются, их ссылки не обходятся
        links: dict[str, None] = {}  # упорядоченное множество
        for href in parsed.hrefs:
            if href.startswith("#"):
                continue  # якорь внутри страницы (сноски, разделы): ни ссылка, ни отфильтрованная ссылка
            url = self._normalizer.normalize(href, base_url)
            if url is None:
                report.filtered_links += 1
            elif url != own_url:  # ссылка на себя
                links[url] = None
        return list(links)


@dataclass(slots=True)
class _Outcome:
    saved: bool = False  # вставлена новая строка: зарезервированный слот израсходован, а не возвращён


@dataclass(slots=True)
class _Run:
    stored: set[str]  # канонические URL в pages
    budget: _PageBudget
    seen: set[str] = field(default_factory=set)  # URL, когда-либо поставленные в очередь (запрошенные и канонические)
    claimed: set[str] = field(default_factory=set)  # канонические URL, чья страница обработана в этом запуске
    aliases: dict[str, str] = field(default_factory=dict)  # URL алиаса -> сохранённый канонический URL (из HTML)


class _PageBudget:
    """``stored + in_flight <= max_pages``: запрос стартует только при свободном слоте; неудачный его возвращает."""

    def __init__(self, max_pages: int, *, already_stored: int) -> None:
        self._max = max_pages
        self.stored = already_stored
        self._in_flight = 0
        self._changed = asyncio.Condition()

    @property
    def exhausted(self) -> bool:
        return self.stored >= self._max

    async def reserve(self) -> bool:
        async with self._changed:
            await self._changed.wait_for(lambda: self.exhausted or self.stored + self._in_flight < self._max)
            if self.exhausted:
                return False
            self._in_flight += 1
            return True

    async def release(self, *, saved: bool) -> None:
        async with self._changed:
            self._in_flight -= 1
            self.stored += int(saved)
            self._changed.notify_all()


def _skip(
    report: CrawlReport, url: str, depth: int, reason: SkipReason, *, detail: str = "", level: int = logging.INFO
) -> list[str]:
    report.skipped[reason] += 1
    _log.log(level, "url skipped", extra={"url": url, "depth": depth, "reason": reason.value, "detail": detail})
    return []


def _limits(limits: CrawlLimits) -> dict[str, int]:
    return {"max_depth": limits.max_depth, "max_pages": limits.max_pages, "concurrency": limits.concurrency}

"""Бизнес-сервисы crawler. ``Crawler.Crawl(seed) error`` из задания соответствует ``crawl(seed)``:
ошибка — это исключение (``CrawlError``), результат — отчёт."""

from __future__ import annotations

from typing import Protocol

from wse_crawler.domain.report import CrawlReport


class CrawlerService(Protocol):
    async def crawl(self, seed: str) -> CrawlReport: ...

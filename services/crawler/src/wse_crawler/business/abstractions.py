"""Business services of the crawler. ``Crawler.Crawl(seed) error`` of the assignment maps to ``crawl(seed)``:
the error is an exception (``CrawlError``), the result is a report."""

from __future__ import annotations

from typing import Protocol

from wse_crawler.domain.report import CrawlReport


class CrawlerService(Protocol):
    async def crawl(self, seed: str) -> CrawlReport: ...

"""What the business layer knows about Wikipedia: a page can be fetched and robots.txt may forbid it."""

from __future__ import annotations

from typing import Protocol

from wse_crawler.domain.page import FetchedPage


class PageFetcher(Protocol):
    async def fetch(self, url: str) -> FetchedPage:
        """Download one HTML page (rate limit, retries and size cap included); raises ``FetchError``."""
        ...


class RobotsPolicy(Protocol):
    def allowed(self, url: str) -> bool: ...

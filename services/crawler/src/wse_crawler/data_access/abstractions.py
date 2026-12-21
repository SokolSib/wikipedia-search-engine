"""DAO of table ``pages``. The DAO never commits: transactions belong to the business layer (architecture.md §4)."""

from __future__ import annotations

from typing import Protocol

from wse_crawler.domain.page import Page


class PageDao(Protocol):
    async def list_urls(self) -> set[str]:
        """Every stored (canonical) URL — the visited set of a resumed crawl."""
        ...

    async def get_html(self, url: str) -> str | None:
        """Stored HTML of a page: links of known pages are taken from PostgreSQL, never downloaded again."""
        ...

    async def insert(self, page: Page) -> bool:
        """``INSERT … ON CONFLICT (url) DO NOTHING``; ``False`` if the URL is already stored."""
        ...

    async def count(self) -> int: ...

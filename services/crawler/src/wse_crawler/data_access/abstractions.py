"""DAO таблицы ``pages``. DAO никогда не делает commit: транзакции принадлежат бизнес-слою (architecture.md §4)."""

from __future__ import annotations

from typing import Protocol

from wse_crawler.domain.page import Page


class PageDao(Protocol):
    async def list_urls(self) -> set[str]:
        """Все сохранённые (канонические) URL — множество посещённых для возобновлённого обхода."""
        ...

    async def get_html(self, url: str) -> str | None:
        """Сохранённый HTML страницы: ссылки известных страниц берутся из PostgreSQL, повторно не скачиваются."""
        ...

    async def insert(self, page: Page) -> bool:
        """``INSERT … ON CONFLICT (url) DO NOTHING``; ``False``, если URL уже сохранён."""
        ...

    async def count(self) -> int: ...

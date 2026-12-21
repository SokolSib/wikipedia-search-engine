"""``PageDao`` on PostgreSQL: SQL from ``scripts/``, executed by the shared ``DbExecutor`` (no commit here)."""

from __future__ import annotations

from wse_common.db import DbExecutor, SqlScriptReader

from wse_crawler.domain.page import Page

_SCRIPTS = SqlScriptReader(__package__ or __name__)


class PgPageDao:
    def __init__(self, executor: DbExecutor) -> None:
        self._db = executor

    async def list_urls(self) -> set[str]:
        rows = await self._db.fetch_all(_SCRIPTS.read("reading/list_urls.sql"))
        return {row["url"] for row in rows}

    async def get_html(self, url: str) -> str | None:
        row = await self._db.fetch_one(_SCRIPTS.read("reading/get_page_html.sql"), {"url": url})
        return None if row is None else str(row["html"])

    async def insert(self, page: Page) -> bool:
        row = await self._db.fetch_one(
            _SCRIPTS.read("writing/insert_page.sql"),
            {"url": page.url, "title": page.title, "html": page.html, "status": page.status},
        )
        return row is not None

    async def count(self) -> int:
        row = await self._db.fetch_one(_SCRIPTS.read("reading/count_pages.sql"))
        return 0 if row is None else int(row["pages"])

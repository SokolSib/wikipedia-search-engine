"""``PageReader`` on PostgreSQL: SQL from ``scripts/``, executed by the shared ``DbExecutor`` (no commit here)."""

from __future__ import annotations

from wse_common.db import DbExecutor, SqlScriptReader

from wse_indexer.domain.page import SourcePage

_SCRIPTS = SqlScriptReader(__package__ or __name__)


class PgPageReader:
    def __init__(self, executor: DbExecutor) -> None:
        self._db = executor

    async def try_lock_run(self) -> bool:
        row = await self._db.fetch_one(_SCRIPTS.read("reading/try_lock_run.sql"))
        return bool(row and row["locked"])

    async def read_batch(self, after_id: int, limit: int) -> list[SourcePage]:
        rows = await self._db.fetch_all(
            _SCRIPTS.read("reading/read_pages_batch.sql"), {"after_id": after_id, "limit": limit}
        )
        return [
            SourcePage(id=int(row["id"]), url=str(row["url"]), title=row["title"], html=str(row["html"]))
            for row in rows
        ]

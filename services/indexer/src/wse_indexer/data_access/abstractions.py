"""Reading table ``pages``. The DAO never commits: transactions belong to the business layer (architecture.md §4)."""

from __future__ import annotations

from typing import Protocol

from wse_indexer.domain.page import SourcePage


class PageDao(Protocol):
    async def try_lock_run(self) -> bool:
        """Transaction-level advisory lock of the indexer: ``False`` if another run holds it."""
        ...

    async def read_batch(self, after_id: int, limit: int) -> list[SourcePage]:
        """Pages with a 2xx ``status`` and ``id > after_id`` in ``id`` order (keyset pagination)."""
        ...

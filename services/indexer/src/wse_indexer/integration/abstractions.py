"""Search index behind a protocol (``EsSearchIndex`` implements it on Elasticsearch)."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any, Protocol

from wse_indexer.domain.page import BulkResult, IndexDocument


class SearchIndex(Protocol):
    async def alias_targets(self, alias: str) -> list[str]:
        """Indices the alias points to (empty: no alias). ``AliasTakenError`` if a concrete index has this name."""
        ...

    async def list_indices(self, pattern: str) -> list[str]: ...

    async def create_index(self, name: str, body: dict[str, Any]) -> None: ...

    async def bulk_index(self, name: str, documents: Sequence[IndexDocument]) -> BulkResult:
        """One ``_bulk`` request (split further only above ``bulk.max_bytes``); per-document failures are returned."""
        ...

    async def finish_load(self, name: str, *, refresh_interval: str, wait_for_status: str) -> None:
        """Restore ``refresh_interval``, refresh and wait for the health status; ``IndexBuildError`` on timeout."""
        ...

    async def count(self, name: str) -> int: ...

    async def switch_alias(self, alias: str, *, to: str, remove_from: Sequence[str]) -> None:
        """One atomic ``_aliases`` request: searches see either the old index or the new one, never none."""
        ...

    async def delete_index(self, name: str) -> None: ...

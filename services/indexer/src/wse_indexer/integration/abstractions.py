"""External systems behind protocols: the search index (``EsSearchIndex``) and the embedding service
(``GrpcEmbeddingClient``). The indexer knows neither the model nor the library behind the vectors (course constraint 4).
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Protocol

from wse_contracts.index_schema import IndexOptions

from wse_indexer.domain.page import BulkResult, IndexDocument


class SearchIndex(Protocol):
    async def alias_targets(self, alias: str) -> list[str]:
        """Indices the alias points to (empty: no alias). ``AliasTakenError`` if a concrete index has this name."""
        ...

    async def list_indices(self, pattern: str) -> list[str]: ...

    async def create_index(self, name: str, options: IndexOptions, *, refresh_interval: str) -> None:
        """Index with the schema of ``wse_contracts.index_schema`` and the given ``refresh_interval``."""
        ...

    async def schema_version(self, name: str) -> int | None:
        """``_meta.schema_version`` of the index; ``None`` if it has none (auto-created by a write)."""
        ...

    async def bulk_index(self, name: str, documents: Sequence[IndexDocument]) -> BulkResult:
        """One ``_bulk`` request (split further only above ``bulk.max_bytes``); per-document failures are returned."""
        ...

    async def finish_load(self, name: str, *, refresh_interval: str, wait_for_status: str) -> None:
        """Restore ``refresh_interval``, refresh and wait for the health status; ``IndexBuildError`` on timeout."""
        ...

    async def count(self, name: str) -> int: ...

    async def switch_alias(self, alias: str, *, to: str, remove_from: Sequence[str]) -> None:
        """One atomic ``_aliases`` request: searches see either the old index or the new one, never none or both.
        ``AliasSwitchRejectedError`` if Elasticsearch rejected it (nothing changed); other errors: state unknown."""
        ...

    async def delete_index(self, name: str) -> None: ...


class EmbeddingClient(Protocol):
    async def wait_ready(self, timeout_s: float) -> None:
        """Wait until the service accepts calls (it listens only after loading the model); ``EmbeddingUnavailableError``
        after ``timeout_s``."""
        ...

    async def embed(self, text: str) -> Sequence[float]:
        """``embedding.EmbeddingService/Embed``. ``EmbeddingUnavailableError`` (unreachable, timeout) or
        ``EmbeddingError`` (rejected, failed). No retries between services (architecture.md §4 integration)."""
        ...

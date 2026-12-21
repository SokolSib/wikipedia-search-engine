"""Protocols of external systems seen by ``business`` (implementations: ``integration.elasticsearch``,
``integration.embedding``)."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any, Protocol

from wse_search_api.domain.result import Readiness, SearchPage
from wse_search_api.domain.suggestion import SuggestPage


class SearchIndex(Protocol):
    async def search(self, body: Mapping[str, Any]) -> SearchPage:
        """Runs a ``_search`` body against the alias. Raises ``SearchError`` subclasses (never client exceptions)."""
        ...

    async def suggest(self, body: Mapping[str, Any]) -> SuggestPage:
        """Runs a ``_search`` body with a ``suggest`` section; the same errors as ``search``."""
        ...

    async def readiness(self) -> Readiness:
        """Elasticsearch answers, the alias exists, its indices carry the schema version of the contract."""
        ...


class EmbeddingClient(Protocol):
    async def embed(self, text: str) -> Sequence[float]:
        """Vector of the query from embedding-service (the model of the documents, course constraint 4).

        Raises ``EmbeddingUnavailableError`` (503), ``EmbeddingTimeoutError`` (504) or ``EmbeddingBackendError`` (502,
        also for a vector whose size is not the one of the index). No retries between services.
        """
        ...

    async def readiness(self) -> str:
        """``"ok"`` when embedding-service accepts calls, otherwise the reason."""
        ...

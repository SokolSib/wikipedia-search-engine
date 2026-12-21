"""Protocols of the business services, used by ``api``."""

from __future__ import annotations

from typing import Protocol

from wse_search_api.domain.query import Bm25Params
from wse_search_api.domain.result import RankedResult, Readiness, SearchResult
from wse_search_api.domain.suggestion import Suggestions


class SearchService(Protocol):
    async def search(
        self,
        text: str,
        *,
        offset: int,
        size: int | None,
        overrides: dict[str, object] | None = None,
        explain: bool = False,
    ) -> SearchResult:
        """BM25 search. ``size`` None = the configured default; ``overrides``/``explain`` need debug mode."""
        ...

    @property
    def defaults(self) -> Bm25Params: ...


class SemanticSearchService(Protocol):
    async def semantic(self, text: str, *, k: int | None, overrides: dict[str, object] | None = None) -> RankedResult:
        """kNN over the query vector. ``k`` None = ``knn.default_k``; ``overrides`` (``num_candidates``,
        ``similarity``) need debug mode."""
        ...


class HybridSearchService(Protocol):
    async def hybrid(self, text: str, *, k: int | None, overrides: dict[str, object] | None = None) -> RankedResult:
        """BM25 + kNN fused by RRF. ``overrides`` (BM25, kNN and RRF knobs) need debug mode."""
        ...


class SuggestService(Protocol):
    async def suggest(self, text: str, *, size: int | None) -> Suggestions:
        """Articles whose title starts like ``text`` and a spelling fix; ``size`` None = ``suggest.default_size``."""
        ...


class ReadinessService(Protocol):
    async def readiness(self) -> Readiness: ...

"""Protocols of the business services, used by ``api``."""

from __future__ import annotations

from typing import Protocol

from wse_search_api.domain.query import Bm25Params
from wse_search_api.domain.result import Readiness, SearchResult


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

    async def readiness(self) -> Readiness: ...

    @property
    def defaults(self) -> Bm25Params: ...

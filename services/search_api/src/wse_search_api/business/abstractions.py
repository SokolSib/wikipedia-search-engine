"""Протоколы бизнес-сервисов, которыми пользуется ``api``."""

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
        """Поиск BM25. ``size`` None = умолчание из конфигурации; ``overrides``/``explain`` требуют debug-режима."""
        ...

    @property
    def defaults(self) -> Bm25Params: ...


class SemanticSearchService(Protocol):
    async def semantic(self, text: str, *, k: int | None, overrides: dict[str, object] | None = None) -> RankedResult:
        """kNN по вектору запроса. ``k`` None = ``knn.default_k``; ``overrides`` (``num_candidates``,
        ``similarity``) требуют debug-режима."""
        ...


class HybridSearchService(Protocol):
    async def hybrid(self, text: str, *, k: int | None, overrides: dict[str, object] | None = None) -> RankedResult:
        """BM25 + kNN, слитые через RRF. ``overrides`` (параметры BM25, kNN и RRF) требуют debug-режима."""
        ...


class SuggestService(Protocol):
    async def suggest(self, text: str, *, size: int | None) -> Suggestions:
        """Статьи, чей заголовок начинается как ``text``, и исправление опечаток; ``size`` None =
        ``suggest.default_size``."""
        ...


class ReadinessService(Protocol):
    async def readiness(self) -> Readiness: ...

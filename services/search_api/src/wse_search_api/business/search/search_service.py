"""BM25 search: validation -> normalization -> query builder -> Elasticsearch (lesson 4, course HW "BM25 Search API").

Limits come from ``config/search-api.yaml`` (sections query, paging); a request beyond them is rejected here, before
Elasticsearch, with an error ``api`` turns into 422/400 (analysis D-go3-2).
"""

from __future__ import annotations

import dataclasses
import logging
import time
from dataclasses import dataclass

from wse_search_api.business.search.normalizer import count_terms, normalize_query
from wse_search_api.business.search.query_builder import build_search_body
from wse_search_api.domain.errors import InvalidQueryError, ResultWindowExceededError
from wse_search_api.domain.query import Bm25Params, SearchQuery
from wse_search_api.domain.result import Readiness, SearchResult
from wse_search_api.integration.abstractions import SearchIndex

_log = logging.getLogger(__name__)
_LOGGED_QUERY_CHARS = 100
_PARAM_NAMES = frozenset(field.name for field in dataclasses.fields(Bm25Params))


@dataclass(frozen=True, slots=True)
class SearchLimits:
    max_query_chars: int = 256
    max_query_terms: int = 32
    default_size: int = 10
    max_size: int = 50
    max_window: int = 10_000  # Elasticsearch index.max_result_window
    timeout_ms: int = 500  # "timeout" of the _search body


class WikiSearchService:
    def __init__(
        self, index: SearchIndex, *, limits: SearchLimits, defaults: Bm25Params, allow_param_overrides: bool
    ) -> None:
        self._index = index
        self._limits = limits
        self._defaults = defaults
        self._allow_overrides = allow_param_overrides

    @property
    def defaults(self) -> Bm25Params:
        return self._defaults

    async def search(
        self,
        text: str,
        *,
        offset: int,
        size: int | None,
        overrides: dict[str, object] | None = None,
        explain: bool = False,
    ) -> SearchResult:
        started = time.perf_counter()
        query = self._validate(text, offset=offset, size=size, overrides=overrides or {}, explain=explain)
        page = await self._index.search(build_search_body(query, timeout_ms=self._limits.timeout_ms))
        result = SearchResult(hits=page.hits, total=page.total, offset=query.offset, size=query.size)
        _log.info(
            "search",
            extra={
                "q": query.text[:_LOGGED_QUERY_CHARS],
                "from": query.offset,
                "size": query.size,
                "hits": len(result.hits),
                "total": result.total,
                "es_took_ms": page.took_ms,
                "took_ms": round((time.perf_counter() - started) * 1000, 1),
                "overrides": sorted(overrides) if overrides else None,
            },
        )
        return result

    async def readiness(self) -> Readiness:
        return await self._index.readiness()

    def _validate(
        self, text: str, *, offset: int, size: int | None, overrides: dict[str, object], explain: bool
    ) -> SearchQuery:
        limits = self._limits
        if (overrides or explain) and not self._allow_overrides:
            raise InvalidQueryError("debug parameters are disabled (debug.allow_param_overrides: false)")
        normalized = normalize_query(text)
        if not normalized:
            raise InvalidQueryError("q must contain at least one non-space character")
        if len(normalized) > limits.max_query_chars:
            raise InvalidQueryError(f"q is longer than {limits.max_query_chars} characters")
        if (terms := count_terms(normalized)) > limits.max_query_terms:
            raise InvalidQueryError(f"q has {terms} terms, at most {limits.max_query_terms} are allowed")
        if offset < 0:
            raise InvalidQueryError("from must be >= 0")
        page_size = limits.default_size if size is None else size
        if not 1 <= page_size <= limits.max_size:
            raise InvalidQueryError(f"size must be between 1 and {limits.max_size}")
        if offset + page_size > limits.max_window:
            raise ResultWindowExceededError(
                f"from + size must not exceed {limits.max_window} (got {offset + page_size})"
            )
        if unknown := sorted(set(overrides) - _PARAM_NAMES):
            raise InvalidQueryError(f"unknown BM25 parameters: {', '.join(unknown)}")
        params = dataclasses.replace(self._defaults, **overrides) if overrides else self._defaults  # type: ignore[arg-type]
        return SearchQuery(text=normalized, offset=offset, size=page_size, params=params, explain=explain)

"""Semantic search (course HW «Vector Search»): validation -> query vector over gRPC -> kNN in Elasticsearch.

The vector comes from embedding-service, the model of the documents (course constraint 4: no inference in
Elasticsearch, none in search-api). Limits are the ones of ``/search`` (query) plus ``knn.max_k``.
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass

from wse_search_api.business.search.search_service import LOGGED_QUERY_CHARS
from wse_search_api.business.search.validation import (
    check_debug_allowed,
    split_overrides,
    validated_text,
    with_overrides,
)
from wse_search_api.business.semantic.knn_query_builder import build_knn_body
from wse_search_api.domain.errors import InvalidQueryError
from wse_search_api.domain.query import MAX_NUM_CANDIDATES, KnnParams, SemanticQuery
from wse_search_api.domain.result import RankedResult, SearchHit
from wse_search_api.integration.abstractions import EmbeddingClient, SearchIndex

_log = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class RankedLimits:
    """Limits of ``/semantic`` and ``/hybrid`` (sections query, knn, search of the config)."""

    max_query_chars: int = 256
    max_query_terms: int = 32
    default_k: int = 10  # the assignment example
    max_k: int = 50
    timeout_ms: int = 500  # "timeout" of the _search body


def validated_k(k: int | None, limits: RankedLimits) -> int:
    value = limits.default_k if k is None else k
    if not 1 <= value <= limits.max_k:
        raise InvalidQueryError(f"k must be between 1 and {limits.max_k}")
    return value


def ranked_hits(hits: tuple[SearchHit, ...]) -> tuple[SearchHit, ...]:
    """kNN hits best first, equal scores by url: a stable order between runs (``/search`` breaks ties by id, ``/hybrid``
    by url). At most ``knn.max_k`` hits, so sorting here costs nothing."""
    return tuple(sorted(hits, key=lambda hit: (-hit.score, hit.url)))


def check_candidates(params: KnnParams, k: int, *, bound: str = "k") -> None:
    """Elasticsearch rejects ``num_candidates < k`` or ``> 10 000`` with 400: answer 422 before calling it.

    ``bound`` names ``k`` in the message: the kNN branch of /hybrid asks for ``window`` neighbours, not ``k``.
    """
    candidates = params.candidates_for(k)
    if not k <= candidates <= MAX_NUM_CANDIDATES:
        raise InvalidQueryError(
            f"num_candidates must be between {bound} ({k}) and {MAX_NUM_CANDIDATES} (got {candidates})"
        )


class WikiSemanticService:
    def __init__(
        self,
        index: SearchIndex,
        embedder: EmbeddingClient,
        *,
        limits: RankedLimits,
        defaults: KnnParams,
        allow_param_overrides: bool,
    ) -> None:
        self._index = index
        self._embedder = embedder
        self._limits = limits
        self._defaults = defaults
        self._allow_overrides = allow_param_overrides

    async def semantic(self, text: str, *, k: int | None, overrides: dict[str, object] | None = None) -> RankedResult:
        started = time.perf_counter()
        query = self._validate(text, k=k, overrides=overrides or {})
        vector = await self._embedder.embed(query.text)
        embedded = time.perf_counter()
        page = await self._index.search(
            build_knn_body(vector, k=query.k, params=query.params, timeout_ms=self._limits.timeout_ms)
        )
        _log.info(
            "semantic",
            extra={
                "q": query.text[:LOGGED_QUERY_CHARS],
                "k": query.k,
                "num_candidates": query.params.candidates_for(query.k),
                "hits": len(page.hits),
                "embed_ms": round((embedded - started) * 1000, 1),
                "es_took_ms": page.took_ms,
                "took_ms": round((time.perf_counter() - started) * 1000, 1),
                "overrides": sorted(overrides) if overrides else None,
            },
        )
        return RankedResult(hits=ranked_hits(page.hits), k=query.k)

    def _validate(self, text: str, *, k: int | None, overrides: dict[str, object]) -> SemanticQuery:
        limits = self._limits
        check_debug_allowed(requested=bool(overrides), allowed=self._allow_overrides)
        normalized = validated_text(text, max_chars=limits.max_query_chars, max_terms=limits.max_query_terms)
        size = validated_k(k, limits)
        (knn,) = split_overrides(overrides, KnnParams)
        params = with_overrides(self._defaults, knn) if knn else self._defaults
        check_candidates(params, size)
        return SemanticQuery(text=normalized, k=size, params=params)

"""Гибридный поиск (урок 6, бонус D-go5-6 B): BM25 и kNN параллельно, слияние через reciprocal rank fusion.

Обе ветки берут свои топ-``hybrid.window`` хитов: BM25 с умолчаниями ``/search`` (``bm25.*``), kNN с умолчаниями
``/semantic`` (``knn.*``). Вектор запроса считается, пока выполняется BM25, поэтому время embedding прячется за ним.
Сбой любой ветки валит запрос (503/504/502): клиент, просивший hybrid, не получит молча BM25.
"""

from __future__ import annotations

import asyncio
import dataclasses
import logging
import time
from collections.abc import Callable, Coroutine
from dataclasses import dataclass
from typing import Any

from wse_search_api.business.hybrid.rrf import Ranking, fuse
from wse_search_api.business.search.query_builder import build_search_body
from wse_search_api.business.search.search_service import LOGGED_QUERY_CHARS
from wse_search_api.business.search.validation import (
    check_debug_allowed,
    split_overrides,
    validated_text,
    with_overrides,
)
from wse_search_api.business.semantic.knn_query_builder import build_knn_body
from wse_search_api.business.semantic.semantic_service import (
    RankedLimits,
    check_candidates,
    ranked_hits,
    validated_k,
)
from wse_search_api.domain.errors import InvalidQueryError
from wse_search_api.domain.query import Bm25Params, HybridParams, KnnParams, SearchQuery
from wse_search_api.domain.result import RankedResult, SearchPage
from wse_search_api.integration.abstractions import EmbeddingClient, SearchIndex

_log = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class HybridDefaults:
    bm25: Bm25Params
    knn: KnnParams
    hybrid: HybridParams


@dataclass(frozen=True, slots=True)
class _HybridQuery:
    text: str
    k: int
    bm25: Bm25Params
    knn: KnnParams
    hybrid: HybridParams


class WikiHybridService:
    def __init__(
        self,
        index: SearchIndex,
        embedder: EmbeddingClient,
        *,
        limits: RankedLimits,
        defaults: HybridDefaults,
        allow_param_overrides: bool,
    ) -> None:
        self._index = index
        self._embedder = embedder
        self._limits = limits
        self._defaults = defaults
        self._allow_overrides = allow_param_overrides

    async def hybrid(self, text: str, *, k: int | None, overrides: dict[str, object] | None = None) -> RankedResult:
        started = time.perf_counter()
        query = self._validate(text, k=k, overrides=overrides or {})
        window = query.hybrid.window
        timeout_ms = self._limits.timeout_ms
        lexical_body = build_search_body(
            SearchQuery(text=query.text, offset=0, size=window, params=query.bm25), timeout_ms=timeout_ms
        )

        async def semantic() -> SearchPage:
            vector = await self._embedder.embed(query.text)
            page = await self._index.search(build_knn_body(vector, k=window, params=query.knn, timeout_ms=timeout_ms))
            return dataclasses.replace(page, hits=ranked_hits(page.hits))  # ранги RRF в порядке /semantic

        # Ветка с весом 0 выключена: она вообще не запускается, так что её сбой (embedding-service лежит) не может
        # уронить запрос и её стоимость не платится (валидация оставляет включённой хотя бы одну ветку).
        branches: dict[str, tuple[float, Callable[[], Coroutine[Any, Any, SearchPage]]]] = {
            "bm25": (query.hybrid.bm25_weight, lambda: self._index.search(lexical_body)),
            "knn": (query.hybrid.knn_weight, semantic),
        }
        try:
            async with asyncio.TaskGroup() as group:  # первый сбой отменяет другую ветку
                tasks = {
                    name: (weight, group.create_task(run())) for name, (weight, run) in branches.items() if weight > 0
                }
        except ExceptionGroup as failed:
            # api отображает одну доменную ошибку в один статус; группа превратилась бы в 500. Первый сбой и есть
            # причина (другую ветку отменили), его собственный traceback сохраняется на исключении.
            raise failed.exceptions[0] from None
        pages = {name: task.result() for name, (_, task) in tasks.items()}
        hits = fuse(
            [Ranking(pages[name].hits, weight) for name, (weight, _) in tasks.items()],
            rank_constant=query.hybrid.rank_constant,
            limit=query.k,
        )
        _log.info(
            "hybrid",
            extra={
                "q": query.text[:LOGGED_QUERY_CHARS],
                "k": query.k,
                "window": window,
                "bm25_hits": len(pages["bm25"].hits) if "bm25" in pages else None,
                "knn_hits": len(pages["knn"].hits) if "knn" in pages else None,
                "hits": len(hits),
                "took_ms": round((time.perf_counter() - started) * 1000, 1),
                "overrides": sorted(overrides) if overrides else None,
            },
        )
        return RankedResult(hits=hits, k=query.k)

    def _validate(self, text: str, *, k: int | None, overrides: dict[str, object]) -> _HybridQuery:
        limits = self._limits
        check_debug_allowed(requested=bool(overrides), allowed=self._allow_overrides)
        normalized = validated_text(text, max_chars=limits.max_query_chars, max_terms=limits.max_query_terms)
        size = validated_k(k, limits)
        bm25, knn, hybrid = split_overrides(overrides, Bm25Params, KnnParams, HybridParams)
        defaults = self._defaults
        fusion = with_overrides(defaults.hybrid, hybrid) if hybrid else defaults.hybrid
        if fusion.window < size:
            raise InvalidQueryError(f"window ({fusion.window}) must not be below k ({size})")
        if fusion.bm25_weight == 0 and fusion.knn_weight == 0:
            raise InvalidQueryError("bm25_weight and knn_weight must not both be 0")
        query = _HybridQuery(
            text=normalized,
            k=size,
            bm25=with_overrides(defaults.bm25, bm25) if bm25 else defaults.bm25,
            knn=with_overrides(defaults.knn, knn) if knn else defaults.knn,
            hybrid=fusion,
        )
        # Типы значений проверяются для обеих веток, а границы ветки — только когда она запускается: ветка с весом 0
        # не запускается, так что knn_weight=0&num_candidates=20 не даёт 422 про kNN-поиск, которого не будет.
        if fusion.knn_weight > 0:
            check_candidates(query.knn, fusion.window, bound="window")
        return query

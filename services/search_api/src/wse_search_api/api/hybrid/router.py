"""``GET /hybrid`` — BM25 + kNN fused by reciprocal rank fusion (lesson 6; bonus, owner decision D-go5-6 B).

Same answer as ``/semantic``; ``score`` is the RRF sum. Debug parameters (``debug.allow_param_overrides: true``): the
RRF knobs, ``num_candidates`` / ``similarity`` of the kNN branch and every BM25 parameter of ``/search``.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query

from wse_search_api.api.dependencies import HybridServiceDep
from wse_search_api.api.query_params import only_query_params
from wse_search_api.api.search.dto import Bm25Overrides
from wse_search_api.api.semantic.dto import RankedResponse
from wse_search_api.api.semantic.mapping import to_ranked_dto
from wse_search_api.api.semantic.router import DEBUG, ERRORS, KParam, NumCandidatesParam, SimilarityParam
from wse_search_api.domain.query import MAX_BOOST

router = APIRouter(tags=["hybrid"])
_OWN_PARAMS = ("q", "k", "rank_constant", "window", "bm25_weight", "knn_weight", "num_candidates", "similarity")


@router.get(
    "/hybrid",
    response_model=RankedResponse,
    responses=ERRORS,
    dependencies=[Depends(only_query_params(_OWN_PARAMS, Bm25Overrides.model_fields))],
    summary="Hybrid search: BM25 and kNN in parallel, reciprocal rank fusion",
)
async def hybrid(
    *,
    service: HybridServiceDep,
    bm25: Annotated[Bm25Overrides, Query()],
    q: Annotated[str, Query(description="Search query")],
    k: KParam = None,
    rank_constant: Annotated[int | None, Query(ge=1, le=1000, description=DEBUG + "; RRF constant c")] = None,
    window: Annotated[int | None, Query(ge=1, le=200, description=DEBUG + "; top N of each branch")] = None,
    bm25_weight: Annotated[float | None, Query(ge=0, le=MAX_BOOST, description=DEBUG)] = None,
    knn_weight: Annotated[float | None, Query(ge=0, le=MAX_BOOST, description=DEBUG)] = None,
    num_candidates: NumCandidatesParam = None,
    similarity: SimilarityParam = None,
) -> RankedResponse:
    given = {
        "rank_constant": rank_constant,
        "window": window,
        "bm25_weight": bm25_weight,
        "knn_weight": knn_weight,
        "num_candidates": num_candidates,
        "similarity": similarity,
    }
    overrides: dict[str, object] = {name: value for name, value in given.items() if value is not None}
    overrides.update(bm25.given())
    return to_ranked_dto(await service.hybrid(q, k=k, overrides=overrides))

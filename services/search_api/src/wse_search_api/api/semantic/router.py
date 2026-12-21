"""``GET /semantic`` — search by meaning (course HW «Vector Search»): query vector over gRPC -> kNN.

Only types are checked here; limits (length of ``q``, range of ``k``) belong to the business service and come from
the configuration. ``num_candidates`` / ``similarity`` work only with ``debug.allow_param_overrides: true``.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query

from wse_search_api.api.dependencies import SemanticServiceDep
from wse_search_api.api.query_params import only_query_params
from wse_search_api.api.search.dto import ErrorResponse
from wse_search_api.api.semantic.dto import RankedResponse
from wse_search_api.api.semantic.mapping import to_ranked_dto
from wse_search_api.domain.query import MAX_NUM_CANDIDATES

router = APIRouter(tags=["semantic"])

ERRORS: dict[int | str, dict[str, object]] = {status: {"model": ErrorResponse} for status in (422, 502, 503, 504)}
DEBUG = "Debug only (debug.allow_param_overrides: true); otherwise 422"
KParam = Annotated[
    int | None, Query(ge=1, description="Number of documents in the answer, 1..knn.max_k (default from config)")
]
NumCandidatesParam = Annotated[
    int | None, Query(ge=1, le=MAX_NUM_CANDIDATES, description=DEBUG + "; kNN candidates per shard, >= k")
]
SimilarityParam = Annotated[float | None, Query(ge=-1, le=1, description=DEBUG + "; minimum raw cosine")]


@router.get(
    "/semantic",
    response_model=RankedResponse,
    responses=ERRORS,
    dependencies=[Depends(only_query_params(("q", "k", "num_candidates", "similarity")))],
    summary="Semantic search: embedding of q over gRPC, kNN on the embedding field",
)
async def semantic(
    *,
    service: SemanticServiceDep,
    q: Annotated[str, Query(description="Search query")],
    k: KParam = None,
    num_candidates: NumCandidatesParam = None,
    similarity: SimilarityParam = None,
) -> RankedResponse:
    given = {"num_candidates": num_candidates, "similarity": similarity}
    overrides: dict[str, object] = {name: value for name, value in given.items() if value is not None}
    return to_ranked_dto(await service.semantic(q, k=k, overrides=overrides))

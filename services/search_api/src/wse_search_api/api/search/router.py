"""``GET /search`` — BM25 full-text search (course HW "BM25 Search API").

Only types are checked here; limits (length of ``q``, ``size``, ``from + size``) belong to the business service and
come from the configuration. Debug parameters work only with ``debug.allow_param_overrides: true``.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query

from wse_search_api.api.dependencies import SearchServiceDep
from wse_search_api.api.query_params import only_query_params
from wse_search_api.api.search.dto import DEBUG_ONLY, Bm25Overrides, ErrorResponse, SearchResponse
from wse_search_api.api.search.mapping import to_dto

router = APIRouter(tags=["search"])

_ERRORS: dict[int | str, dict[str, object]] = {status: {"model": ErrorResponse} for status in (400, 422, 502, 503, 504)}


@router.get(
    "/search",
    response_model=SearchResponse,
    response_model_exclude_none=True,
    responses=_ERRORS,
    dependencies=[Depends(only_query_params(("q", "from", "size", "explain"), Bm25Overrides.model_fields))],
    summary="BM25 search: multi_match over title^3 and body^1",
)
async def search(
    *,
    service: SearchServiceDep,
    bm25: Annotated[Bm25Overrides, Query()],
    q: Annotated[str, Query(description="Search query")],
    from_: Annotated[int, Query(alias="from", description="Offset of the first hit")] = 0,
    size: Annotated[int | None, Query(description="Page size (default from config)")] = None,
    explain: Annotated[bool, Query(description=DEBUG_ONLY + "; adds Elasticsearch explanation to each hit")] = False,
) -> SearchResponse:
    result = await service.search(q, offset=from_, size=size, overrides=bm25.given(), explain=explain)
    return to_dto(result)

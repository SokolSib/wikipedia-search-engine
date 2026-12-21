"""``GET /search`` — BM25 full-text search (course HW "BM25 Search API").

Only types are checked here; limits (length of ``q``, ``size``, ``from + size``) belong to the business service and
come from the configuration. Debug parameters work only with ``debug.allow_param_overrides: true``.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Query

from wse_search_api.api.dependencies import SearchServiceDep
from wse_search_api.api.search.dto import ErrorResponse, SearchResponse
from wse_search_api.api.search.mapping import to_dto
from wse_search_api.domain.query import (
    FUZZINESS_PATTERN,
    MAX_BOOST,
    MAX_FUZZINESS_TERMS,
    MINIMUM_SHOULD_MATCH_PATTERN,
    MultiMatchType,
    Operator,
)

router = APIRouter(tags=["search"])

_ERRORS: dict[int | str, dict[str, object]] = {status: {"model": ErrorResponse} for status in (400, 422, 502, 503, 504)}
_DEBUG = "Debug only (debug.allow_param_overrides: true); otherwise 422"


@router.get(
    "/search",
    response_model=SearchResponse,
    response_model_exclude_none=True,
    responses=_ERRORS,
    summary="BM25 search: multi_match over title^3 and body^1",
)
async def search(
    *,
    service: SearchServiceDep,
    q: Annotated[str, Query(description="Search query")],
    from_: Annotated[int, Query(alias="from", description="Offset of the first hit")] = 0,
    size: Annotated[int | None, Query(description="Page size (default from config)")] = None,
    title_boost: Annotated[float | None, Query(gt=0, le=MAX_BOOST, description=_DEBUG)] = None,
    body_boost: Annotated[float | None, Query(gt=0, le=MAX_BOOST, description=_DEBUG)] = None,
    type: Annotated[MultiMatchType | None, Query(description=_DEBUG)] = None,  # the Elasticsearch name
    tie_breaker: Annotated[float | None, Query(ge=0, le=1, description=_DEBUG)] = None,
    operator: Annotated[Operator | None, Query(description=_DEBUG)] = None,
    minimum_should_match: Annotated[str | None, Query(pattern=MINIMUM_SHOULD_MATCH_PATTERN, description=_DEBUG)] = None,
    fuzziness: Annotated[str | None, Query(pattern=FUZZINESS_PATTERN, description=_DEBUG)] = None,
    fuzziness_max_terms: Annotated[int | None, Query(ge=1, le=MAX_FUZZINESS_TERMS, description=_DEBUG)] = None,
    phrase_boost: Annotated[float | None, Query(ge=0, le=MAX_BOOST, description=_DEBUG)] = None,
    explain: Annotated[bool, Query(description=_DEBUG + "; adds Elasticsearch explanation to each hit")] = False,
) -> SearchResponse:
    given = {
        "title_boost": title_boost,
        "body_boost": body_boost,
        "type": type,
        "tie_breaker": tie_breaker,
        "operator": operator,
        "minimum_should_match": minimum_should_match,
        "fuzziness": fuzziness,
        "fuzziness_max_terms": fuzziness_max_terms,
        "phrase_boost": phrase_boost,
    }
    overrides: dict[str, object] = {name: value for name, value in given.items() if value is not None}
    result = await service.search(q, offset=from_, size=size, overrides=overrides, explain=explain)
    return to_dto(result)

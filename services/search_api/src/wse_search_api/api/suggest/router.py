"""``GET /suggest`` — подсказки при наборе в поисковой строке веб-UI (go 6, не задание курса).

Короткий ``q`` (меньше ``suggest.min_chars``) — валидный запрос с пустым ответом: строка шлёт запрос на каждое
нажатие клавиши.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query

from wse_search_api.api.dependencies import SuggestServiceDep
from wse_search_api.api.query_params import only_query_params
from wse_search_api.api.search.dto import ErrorResponse
from wse_search_api.api.suggest.dto import SuggestResponse
from wse_search_api.api.suggest.mapping import to_suggest_dto

router = APIRouter(tags=["suggest"])

ERRORS: dict[int | str, dict[str, object]] = {status: {"model": ErrorResponse} for status in (422, 502, 503, 504)}


@router.get(
    "/suggest",
    response_model=SuggestResponse,
    responses=ERRORS,
    dependencies=[Depends(only_query_params(("q", "size")))],
    summary="Search-box suggestions: articles by title prefix and a spelling fix",
)
async def suggest(
    *,
    service: SuggestServiceDep,
    q: Annotated[str, Query(description="What is typed so far")],
    size: Annotated[
        int | None, Query(ge=1, description="Articles at most, 1..suggest.max_size (default from config)")
    ] = None,
) -> SuggestResponse:
    return to_suggest_dto(await service.suggest(q, size=size))

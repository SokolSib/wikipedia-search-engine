"""Domain -> DTO for ``/semantic`` and ``/hybrid`` (architecture.md §4, api)."""

from __future__ import annotations

from wse_search_api.api.semantic.dto import RankedHitDto, RankedResponse
from wse_search_api.domain.result import RankedResult


def to_ranked_dto(result: RankedResult) -> RankedResponse:
    return RankedResponse(hits=[RankedHitDto(title=hit.title, url=hit.url, score=hit.score) for hit in result.hits])

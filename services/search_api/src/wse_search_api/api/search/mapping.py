"""Domain -> DTO: domain models never leave the service (architecture.md §4, api)."""

from __future__ import annotations

from wse_search_api.api.search.dto import SearchHitDto, SearchResponse
from wse_search_api.domain.result import SearchHit, SearchResult


def to_dto(result: SearchResult) -> SearchResponse:
    return SearchResponse(
        hits=[_hit(hit) for hit in result.hits], total=result.total, from_=result.offset, size=result.size
    )


def _hit(hit: SearchHit) -> SearchHitDto:
    return SearchHitDto(title=hit.title, url=hit.url, score=hit.score, explanation=hit.explanation)

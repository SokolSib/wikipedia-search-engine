"""Domain -> DTO for ``/suggest`` (architecture.md §4, api)."""

from __future__ import annotations

from wse_search_api.api.suggest.dto import SuggestedArticleDto, SuggestResponse
from wse_search_api.domain.suggestion import Suggestions


def to_suggest_dto(result: Suggestions) -> SuggestResponse:
    return SuggestResponse(
        articles=[SuggestedArticleDto(title=article.title, url=article.url) for article in result.articles],
        did_you_mean=result.did_you_mean,
    )

"""REST contract of ``GET /suggest`` (go 6, D-go6-15 A): suggestions for the search box of the web UI."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class SuggestedArticleDto(BaseModel):
    model_config = ConfigDict(frozen=True)

    title: str
    url: str


class SuggestResponse(BaseModel):
    model_config = ConfigDict(frozen=True)

    articles: list[SuggestedArticleDto] = Field(
        description="Articles whose title has every word of q, the last one as a prefix (best match first)"
    )
    did_you_mean: str | None = Field(
        description="q with misspelled words replaced by words of the index; null when nothing to fix or articles match"
    )

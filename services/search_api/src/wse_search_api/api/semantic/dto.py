"""REST contract of ``GET /semantic`` and ``GET /hybrid``: exactly the assignment ``{"hits":[{title,url,score}]}``
(owner decision D-go5-1 A: kNN has no paging, ``k`` is known to the client)."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class RankedHitDto(BaseModel):
    model_config = ConfigDict(frozen=True)

    title: str
    url: str
    score: float = Field(
        description="/semantic: Elasticsearch _score of cosine = (1 + cos) / 2, 0..1; /hybrid: RRF sum of weight / (c + rank)"
    )


class RankedResponse(BaseModel):
    model_config = ConfigDict(frozen=True)

    hits: list[RankedHitDto] = Field(description="Top k documents by descending score")

"""REST-контракт ``GET /semantic`` и ``GET /hybrid``: ровно формат задания ``{"hits":[{title,url,score}]}``
(решение владельца D-go5-1 A: у kNN нет пагинации, ``k`` клиенту известен)."""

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

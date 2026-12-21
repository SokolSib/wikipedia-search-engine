"""REST contract of ``GET /search``: the assignment ``{"hits":[{title,url,score}]}`` plus ``total``, ``from``, ``size``
(owner decision D-go3-1 B: a superset, the assignment client ignores the extra fields)."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class SearchHitDto(BaseModel):
    model_config = ConfigDict(frozen=True)

    title: str
    url: str
    score: float = Field(description="Raw BM25 score of Elasticsearch: comparable within one response only")
    explanation: dict[str, Any] | None = Field(default=None, description="Debug mode with explain=true only")


class SearchResponse(BaseModel):
    model_config = ConfigDict(frozen=True, serialize_by_alias=True, validate_by_name=True)

    hits: list[SearchHitDto]
    total: int = Field(description="Number of matching documents")
    from_: int = Field(alias="from", description="Offset of the first hit")
    size: int = Field(description="Requested page size")


class ErrorDetail(BaseModel):
    code: str
    message: str
    details: list[dict[str, Any]] | None = None


class ErrorResponse(BaseModel):
    error: ErrorDetail

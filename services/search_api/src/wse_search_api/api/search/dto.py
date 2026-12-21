"""REST-контракт ``GET /search``: формат задания ``{"hits":[{title,url,score}]}`` плюс ``total``, ``from``, ``size``
(решение владельца D-go3-1 B: надмножество, клиент задания лишние поля игнорирует)."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from wse_search_api.domain.query import (
    FUZZINESS_PATTERN,
    MAX_BOOST,
    MAX_FUZZINESS_TERMS,
    MINIMUM_SHOULD_MATCH_PATTERN,
    MultiMatchType,
    Operator,
)

DEBUG_ONLY = "Debug only (debug.allow_param_overrides: true); otherwise 422"


class Bm25Overrides(BaseModel):
    """Параметры BM25 как query-параметры ``/search`` и ``/hybrid`` (только отладка). Имена = поля ``Bm25Params``."""

    model_config = ConfigDict(frozen=True)

    title_boost: float | None = Field(default=None, gt=0, le=MAX_BOOST, description=DEBUG_ONLY)
    body_boost: float | None = Field(default=None, gt=0, le=MAX_BOOST, description=DEBUG_ONLY)
    type: MultiMatchType | None = Field(default=None, description=DEBUG_ONLY)  # имя из Elasticsearch
    tie_breaker: float | None = Field(default=None, ge=0, le=1, description=DEBUG_ONLY)
    operator: Operator | None = Field(default=None, description=DEBUG_ONLY)
    minimum_should_match: str | None = Field(default=None, pattern=MINIMUM_SHOULD_MATCH_PATTERN, description=DEBUG_ONLY)
    fuzziness: str | None = Field(default=None, pattern=FUZZINESS_PATTERN, description=DEBUG_ONLY)
    fuzziness_max_terms: int | None = Field(default=None, ge=1, le=MAX_FUZZINESS_TERMS, description=DEBUG_ONLY)
    phrase_boost: float | None = Field(default=None, ge=0, le=MAX_BOOST, description=DEBUG_ONLY)

    def given(self) -> dict[str, object]:
        return {name: value for name, value in self.model_dump().items() if value is not None}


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

"""Settings schema of search-api: ``config/common.yaml`` + ``config/search-api.yaml`` + env ``SEARCH_API__<SECTION>__<KEY>``.

Every key, its default, range and when it applies: ``docs/tuning.md`` (section Search API). All of them apply on
restart: no cache and no live reload (owner decision D-go3-7 A); tuning experiments use debug overrides per request.
"""

from __future__ import annotations

from typing import Self

from pydantic import Field, model_validator
from wse_settings import SettingsModel
from wse_settings.sections import ElasticsearchSettings, LoggingSettings

from wse_search_api.domain.query import (
    FUZZINESS_PATTERN,
    MAX_BOOST,
    MAX_FUZZINESS_TERMS,
    MAX_NUM_CANDIDATES,
    MINIMUM_SHOULD_MATCH_PATTERN,
    MultiMatchType,
    Operator,
)
from wse_search_api.domain.suggestion import CorrectionField

SERVICE_NAME = "search-api"


class ServerSection(SettingsModel):
    host: str = Field(min_length=1)
    port: int = Field(ge=1, le=65535)
    graceful_shutdown_s: int = Field(ge=1, le=120)


class IndexSection(SettingsModel):
    alias: str = Field(pattern=r"^[a-z0-9][a-z0-9_\-]*$")


class Bm25Section(SettingsModel):
    title_boost: float = Field(gt=0, le=MAX_BOOST)
    body_boost: float = Field(gt=0, le=MAX_BOOST)
    multi_match_type: MultiMatchType
    tie_breaker: float = Field(ge=0, le=1)
    operator: Operator
    minimum_should_match: str = Field(pattern=MINIMUM_SHOULD_MATCH_PATTERN)
    fuzziness: str = Field(pattern=FUZZINESS_PATTERN)
    fuzziness_max_terms: int = Field(ge=1, le=MAX_FUZZINESS_TERMS)
    phrase_boost: float = Field(ge=0, le=MAX_BOOST)


class PagingSection(SettingsModel):
    default_size: int = Field(ge=1, le=100)
    max_size: int = Field(ge=1, le=100)
    max_window: int = Field(ge=1, le=10_000)

    @model_validator(mode="after")
    def _bounds(self) -> Self:
        if self.default_size > self.max_size:
            raise ValueError(f"default_size ({self.default_size}) must not exceed max_size ({self.max_size})")
        if self.max_size > self.max_window:
            raise ValueError(f"max_size ({self.max_size}) must not exceed max_window ({self.max_window})")
        return self


class QuerySection(SettingsModel):
    max_len: int = Field(ge=1, le=1024)
    max_terms: int = Field(ge=1, le=128)


class SearchSection(SettingsModel):
    timeout_ms: int = Field(ge=10, le=30_000)
    request_timeout_ms: int = Field(ge=50, le=60_000)
    # HTTP connections to Elasticsearch per node. The wait for a free connection counts into request_timeout_ms:
    # a burst beyond the pool answers 504 even though Elasticsearch itself is fast.
    connections_per_node: int = Field(ge=1, le=256)

    @model_validator(mode="after")
    def _client_waits_longer(self) -> Self:
        if self.request_timeout_ms <= self.timeout_ms:
            raise ValueError(
                f"request_timeout_ms ({self.request_timeout_ms}) must exceed timeout_ms ({self.timeout_ms}): "
                "otherwise the client gives up before Elasticsearch reports timed_out"
            )
        return self


class EmbeddingSection(SettingsModel):
    address: str = Field(pattern=r"^[^\s:]+:[0-9]{1,5}$")  # host:port of embedding-service (config/common.yaml)
    timeout_ms: int = Field(ge=10, le=10_000)  # deadline of the Embed call of one query (lesson 5: ~200-300 ms in all)
    ready_timeout_ms: int = Field(ge=10, le=10_000)  # /ready: how long to wait for the channel to become READY
    max_message_mb: int = Field(ge=1, le=64)


class KnnSection(SettingsModel):
    default_k: int = Field(ge=1, le=100)
    max_k: int = Field(ge=1, le=100)
    num_candidates_factor: int = Field(ge=1, le=100)
    min_num_candidates: int = Field(ge=1, le=MAX_NUM_CANDIDATES)
    similarity: float | None = Field(ge=-1, le=1)  # minimum raw cosine; null = off (D-go5-7 A)

    @model_validator(mode="after")
    def _bounds(self) -> Self:
        if self.default_k > self.max_k:
            raise ValueError(f"default_k ({self.default_k}) must not exceed max_k ({self.max_k})")
        return self


class HybridSection(SettingsModel):
    rank_constant: int = Field(ge=1, le=1000)
    window: int = Field(ge=1, le=200)
    bm25_weight: float = Field(ge=0, le=MAX_BOOST)
    knn_weight: float = Field(ge=0, le=MAX_BOOST)

    @model_validator(mode="after")
    def _some_weight(self) -> Self:
        if self.bm25_weight == 0 and self.knn_weight == 0:
            raise ValueError("bm25_weight and knn_weight must not both be 0")
        return self


class SuggestSection(SettingsModel):
    default_size: int = Field(ge=1, le=50)
    max_size: int = Field(ge=1, le=50)
    min_chars: int = Field(ge=1, le=64)  # shorter q -> empty answer without Elasticsearch
    correction_field: CorrectionField  # where "did you mean" takes its words from
    max_edits: int = Field(ge=1, le=2)  # Elasticsearch term suggester allows 1 or 2

    @model_validator(mode="after")
    def _bounds(self) -> Self:
        if self.default_size > self.max_size:
            raise ValueError(f"default_size ({self.default_size}) must not exceed max_size ({self.max_size})")
        return self


class DebugSection(SettingsModel):
    allow_param_overrides: bool


class SearchApiSettings(SettingsModel):
    elasticsearch: ElasticsearchSettings
    logging: LoggingSettings
    server: ServerSection
    index: IndexSection
    bm25: Bm25Section
    paging: PagingSection
    query: QuerySection
    search: SearchSection
    embedding: EmbeddingSection
    knn: KnnSection
    hybrid: HybridSection
    suggest: SuggestSection
    debug: DebugSection

    @model_validator(mode="after")
    def _window_covers_k(self) -> Self:
        if self.hybrid.window < self.knn.max_k:
            raise ValueError(f"hybrid.window ({self.hybrid.window}) must not be below knn.max_k ({self.knn.max_k})")
        return self

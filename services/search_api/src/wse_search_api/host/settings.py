"""Settings schema of search-api: ``config/common.yaml`` + ``config/search-api.yaml`` + env ``SEARCH_API__<SECTION>__<KEY>``.

Every key, its default, range and when it applies: ``docs/tuning.md`` (section Search API). All of them apply on
restart: no cache and no live reload (owner decision D-go3-7 A); tuning experiments use debug overrides per request.
"""

from __future__ import annotations

from typing import Self

from pydantic import Field, model_validator
from wse_settings import SettingsModel
from wse_settings.sections import ElasticsearchSettings, LoggingSettings

from wse_search_api.domain.query import MultiMatchType, Operator

SERVICE_NAME = "search-api"


class ServerSection(SettingsModel):
    host: str = Field(min_length=1)
    port: int = Field(ge=1, le=65535)
    graceful_shutdown_s: int = Field(ge=1, le=120)


class IndexSection(SettingsModel):
    alias: str = Field(pattern=r"^[a-z0-9][a-z0-9_\-]*$")


class Bm25Section(SettingsModel):
    title_boost: float = Field(gt=0, le=20)
    body_boost: float = Field(gt=0, le=20)
    multi_match_type: MultiMatchType
    tie_breaker: float = Field(ge=0, le=1)
    operator: Operator
    minimum_should_match: str = Field(pattern=r"^(|-?[0-9]{1,3}%?)$")
    fuzziness: str = Field(pattern=r"^(|AUTO|[0-2])$")
    fuzziness_max_terms: int = Field(ge=1, le=32)
    phrase_boost: float = Field(ge=0, le=20)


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

    @model_validator(mode="after")
    def _client_waits_longer(self) -> Self:
        if self.request_timeout_ms <= self.timeout_ms:
            raise ValueError(
                f"request_timeout_ms ({self.request_timeout_ms}) must exceed timeout_ms ({self.timeout_ms}): "
                "otherwise the client gives up before Elasticsearch reports timed_out"
            )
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
    debug: DebugSection

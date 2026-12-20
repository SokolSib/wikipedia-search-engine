"""Sections shared by several services (``config/common.yaml``). A service schema composes the ones it uses."""

from __future__ import annotations

from enum import StrEnum
from typing import Self

from pydantic import Field, SecretStr, model_validator

from wse_settings.loader import SettingsModel


class PostgresSettings(SettingsModel):
    host: str = Field(min_length=1)
    port: int = Field(ge=1, le=65535)
    database: str = Field(min_length=1)
    user: str = Field(min_length=1)
    password: SecretStr
    pool_min_size: int = Field(ge=1, le=50)
    pool_max_size: int = Field(ge=1, le=50)
    connect_timeout_s: int = Field(ge=1, le=60)
    statement_timeout_ms: int = Field(ge=100, le=600_000)
    slow_query_ms: int = Field(ge=0, le=60_000)

    @model_validator(mode="after")
    def _pool_bounds(self) -> Self:
        if self.pool_min_size > self.pool_max_size:
            raise ValueError(
                f"pool_min_size ({self.pool_min_size}) must not exceed pool_max_size ({self.pool_max_size})"
            )
        return self


class ElasticsearchSettings(SettingsModel):
    url: str = Field(pattern=r"^https?://")
    request_timeout_s: int = Field(ge=1, le=120)


class LogLevel(StrEnum):
    DEBUG = "DEBUG"
    INFO = "INFO"
    WARNING = "WARNING"
    ERROR = "ERROR"


class LogFormat(StrEnum):
    JSON = "json"
    TEXT = "text"


class LoggingSettings(SettingsModel):
    level: LogLevel
    format: LogFormat

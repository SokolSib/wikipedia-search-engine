"""Схема настроек crawler: ``config/common.yaml`` + ``config/crawler.yaml`` + env ``CRAWLER__<SECTION>__<KEY>``.

Каждый ключ, его значение по умолчанию, диапазон и эффект: ``docs/tuning.md`` (раздел Crawler).
"""

from __future__ import annotations

from typing import Self
from urllib.parse import urlsplit

from pydantic import Field, model_validator
from wse_settings import SettingsModel
from wse_settings.sections import LoggingSettings, PostgresSettings

SERVICE_NAME = "crawler"


class CrawlSection(SettingsModel):
    seed_url: str = Field(pattern=r"^https://")
    max_depth: int = Field(ge=0, le=10)
    max_pages: int = Field(ge=1, le=100_000)
    allowed_host: str = Field(min_length=1)
    excluded_namespaces: list[str]
    content_selector: str = Field(min_length=1)

    @model_validator(mode="after")
    def _seed_on_allowed_host(self) -> Self:
        if urlsplit(self.seed_url).hostname != self.allowed_host:
            raise ValueError(f"seed_url host must be allowed_host ({self.allowed_host})")
        return self


class HttpSection(SettingsModel):
    concurrency: int = Field(ge=1, le=16)
    rate_limit_rps: float = Field(ge=0.1, le=20)
    request_timeout_s: float = Field(ge=1, le=120)
    max_retries: int = Field(ge=0, le=10)
    backoff_base_s: float = Field(ge=0.1, le=10)
    max_backoff_s: float = Field(ge=1, le=300)
    max_redirects: int = Field(ge=0, le=20)
    user_agent: str = Field(min_length=1)
    respect_robots: bool
    max_html_bytes: int = Field(ge=65_536, le=52_428_800)

    @model_validator(mode="after")
    def _backoff_bounds(self) -> Self:
        if self.backoff_base_s > self.max_backoff_s:
            raise ValueError(
                f"backoff_base_s ({self.backoff_base_s}) must not exceed max_backoff_s ({self.max_backoff_s})"
            )
        return self


class CrawlerSettings(SettingsModel):
    postgres: PostgresSettings
    logging: LoggingSettings
    crawl: CrawlSection
    http: HttpSection

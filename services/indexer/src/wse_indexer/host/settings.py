"""Схема настроек индексатора: ``config/common.yaml`` + ``config/indexer.yaml`` + env ``INDEXER__<SECTION>__<KEY>``.

Каждый ключ, его умолчание, диапазон и когда он применяется: ``docs/tuning.md`` (раздел Indexer).
"""

from __future__ import annotations

from enum import StrEnum
from typing import Self

from pydantic import Field, model_validator
from wse_contracts.index_schema import Analyzer, VectorIndexType
from wse_settings import SettingsModel
from wse_settings.sections import ElasticsearchSettings, LoggingSettings, PostgresSettings

from wse_indexer.business.index.embedding_text import TextSource

SERVICE_NAME = "indexer"
_INTERVAL = r"^(-1|[1-9][0-9]*(ms|s|m))$"


class HealthStatus(StrEnum):
    YELLOW = "yellow"
    GREEN = "green"


class IndexSection(SettingsModel):
    alias: str = Field(pattern=r"^[a-z0-9][a-z0-9_\-]*$")  # имена индексов Elasticsearch — в нижнем регистре
    keep_previous: int = Field(ge=0, le=5)
    analyzer: Analyzer
    synonyms: list[str]
    bm25_k1: float = Field(ge=0, le=3)
    bm25_b: float = Field(ge=0, le=1)
    title_bm25_b: float = Field(ge=0, le=1)
    shards: int = Field(ge=1, le=8)
    replicas: int = Field(ge=0, le=2)
    refresh_interval: str = Field(pattern=_INTERVAL)
    wait_for_status: HealthStatus
    ready_timeout_s: int = Field(ge=1, le=600)


class BulkSection(SettingsModel):
    batch_docs: int = Field(ge=1, le=5000)
    max_bytes: int = Field(ge=1_048_576, le=104_857_600)
    max_retries: int = Field(ge=0, le=10)
    initial_backoff_s: float = Field(ge=0.1, le=30)
    max_backoff_s: float = Field(ge=1, le=600)
    max_failed_docs: int = Field(ge=0)
    refresh_interval_during_load: str = Field(pattern=_INTERVAL)
    request_timeout_s: float = Field(gt=0, le=600)

    @model_validator(mode="after")
    def _backoff_bounds(self) -> Self:
        if self.initial_backoff_s > self.max_backoff_s:
            raise ValueError(
                f"initial_backoff_s ({self.initial_backoff_s}) must not exceed max_backoff_s ({self.max_backoff_s})"
            )
        return self


class ReadSection(SettingsModel):
    batch_size: int = Field(ge=1, le=10_000)


class BodySection(SettingsModel):
    content_selector: str = Field(min_length=1)
    exclude_selectors: list[str]
    exclude_sections: list[str]
    max_chars: int = Field(ge=0, le=10_000_000)


class EmbeddingSection(SettingsModel):
    address: str = Field(pattern=r"^[^\s:]+:[0-9]{1,5}$")  # host:port embedding-service (config/common.yaml)
    text_source: TextSource  # решение владельца go 4 (D-go4-1 B): title + вводные абзацы
    max_chars: int = Field(ge=100, le=20_000)
    concurrency: int = Field(ge=1, le=32)
    timeout_s: float = Field(gt=0, le=120)
    ready_timeout_s: float = Field(gt=0, le=600)
    max_message_mb: int = Field(ge=1, le=64)


class VectorsSection(SettingsModel):
    dims: int = Field(ge=1, le=4096)  # dense_vector.dims; старт падает, если embedding-service вернёт другой размер
    index_type: VectorIndexType  # решение владельца go 4 (D-go4-4 A): hnsw, без квантизации
    hnsw_m: int = Field(ge=2, le=512)
    hnsw_ef_construction: int = Field(ge=10, le=3200)


class IndexerSettings(SettingsModel):
    postgres: PostgresSettings
    elasticsearch: ElasticsearchSettings
    logging: LoggingSettings
    index: IndexSection
    bulk: BulkSection
    read: ReadSection
    body: BodySection
    embedding: EmbeddingSection
    vectors: VectorsSection


def config_warnings(settings: IndexerSettings) -> list[str]:
    """Допустимые, но подозрительные сочетания, пишутся в лог на старте. Не ошибки: зависят от кластера, не от файла."""
    warnings: list[str] = []
    if settings.index.replicas > 0 and settings.index.wait_for_status is HealthStatus.GREEN:
        # Green требует назначения всех реплик, т. е. узла на копию: на кластере нормально,
        # на одном узле — верный timeout.
        warnings.append(
            f"index.replicas = {settings.index.replicas} with index.wait_for_status = green: on a single-node "
            f"Elasticsearch the index never becomes green and every run fails after index.ready_timeout_s"
        )
    return warnings

"""Settings schema of embedding-service: ``config/common.yaml`` + ``config/embedding-service.yaml`` + env
``EMBEDDING_SERVICE__<SECTION>__<KEY>``.

Every key, its default, range and when it applies: ``docs/tuning.md`` (section Embedding Service). All of them apply on
restart; ``model.*`` except ``device``/``torch_threads`` change the vectors, so the index has to be rebuilt (reindex).
"""

from __future__ import annotations

from enum import StrEnum

from pydantic import Field
from wse_settings import SettingsModel
from wse_settings.sections import LoggingSettings

SERVICE_NAME = "embedding-service"


class Device(StrEnum):
    CPU = "cpu"  # the only one supported: torch is the CPU build (D-go4-9)


class ModelSection(SettingsModel):
    name: str = Field(min_length=1)
    revision: str = Field(pattern=r"^[0-9a-f]{40}$")  # a Hugging Face commit: the same weights everywhere (Q-10)
    expected_dims: int = Field(ge=1, le=4096)  # = dense_vector.dims of the index; the start fails otherwise
    normalize: bool
    max_seq_length: int = Field(ge=16, le=512)
    device: Device
    torch_threads: int = Field(ge=0, le=64)  # 0 = torch default (all cores)


class ServerSection(SettingsModel):
    host: str = Field(min_length=1)
    port: int = Field(ge=1, le=65535)
    inference_workers: int = Field(ge=1, le=8)
    max_concurrent_rpcs: int = Field(ge=1, le=10_000)  # more -> RESOURCE_EXHAUSTED at once instead of a growing queue
    max_text_chars: int = Field(ge=1, le=1_000_000)
    grpc_max_message_mb: int = Field(ge=1, le=64)
    warmup_on_start: bool
    graceful_shutdown_s: float = Field(ge=0, le=60)


class EmbeddingServiceSettings(SettingsModel):
    logging: LoggingSettings
    model: ModelSection
    server: ServerSection

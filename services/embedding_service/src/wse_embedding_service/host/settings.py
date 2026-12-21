"""Settings schema of embedding-service: ``config/common.yaml`` + ``config/embedding-service.yaml`` + env
``EMBEDDING_SERVICE__<SECTION>__<KEY>``.

Every key, its default, range and when it applies: ``docs/tuning.md`` (section Embedding Service). All of them apply on
restart; ``model.*`` except ``device``/``torch_threads`` change the vectors, so the index has to be rebuilt (reindex).
"""

from __future__ import annotations

from enum import StrEnum
from typing import Self

from pydantic import Field, model_validator
from wse_settings import SettingsModel
from wse_settings.sections import LoggingSettings

SERVICE_NAME = "embedding-service"
_MB = 1024 * 1024
_UTF8_MAX_BYTES_PER_CHAR = 4
_REQUEST_OVERHEAD_BYTES = 16  # EmbedRequest framing around the text: field tag + varint length (<= 6 bytes)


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

    @model_validator(mode="after")
    def _text_fits_a_message(self) -> Self:
        # A text the service accepts must also fit one gRPC message: otherwise it is refused by the transport
        # (RESOURCE_EXHAUSTED) before max_text_chars could answer INVALID_ARGUMENT. Worst case: 4 UTF-8 bytes a char.
        needed = self.max_text_chars * _UTF8_MAX_BYTES_PER_CHAR + _REQUEST_OVERHEAD_BYTES
        if needed > self.grpc_max_message_mb * _MB:
            raise ValueError(
                f"max_text_chars ({self.max_text_chars}) needs up to {needed} bytes in a request, more than "
                f"grpc_max_message_mb ({self.grpc_max_message_mb} MiB): lower the first or raise the second"
            )
        return self


class EmbeddingServiceSettings(SettingsModel):
    logging: LoggingSettings
    model: ModelSection
    server: ServerSection

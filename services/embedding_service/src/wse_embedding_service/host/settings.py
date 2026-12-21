"""Схема настроек embedding-service: ``config/common.yaml`` + ``config/embedding-service.yaml`` + env
``EMBEDDING_SERVICE__<SECTION>__<KEY>``.

Каждый ключ, его умолчание, диапазон и когда он применяется: ``docs/tuning.md`` (раздел Embedding Service). Все
применяются при рестарте; ``model.*``, кроме ``device``/``torch_threads``, меняют векторы, поэтому индекс нужно
перестроить (reindex).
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
_REQUEST_OVERHEAD_BYTES = 16  # обрамление текста в EmbedRequest: тег поля + длина varint (<= 6 байт)


class Device(StrEnum):
    CPU = "cpu"  # единственный поддерживаемый: torch — CPU-сборка (D-go4-9)


class ModelSection(SettingsModel):
    name: str = Field(min_length=1)
    revision: str = Field(pattern=r"^[0-9a-f]{40}$")  # коммит Hugging Face: одни и те же веса везде (Q-10)
    expected_dims: int = Field(ge=1, le=4096)  # = dense_vector.dims индекса; иначе старт падает
    normalize: bool
    max_seq_length: int = Field(ge=16, le=512)
    device: Device
    torch_threads: int = Field(ge=0, le=64)  # 0 = умолчание torch (все ядра)


class ServerSection(SettingsModel):
    host: str = Field(min_length=1)
    port: int = Field(ge=1, le=65535)
    inference_workers: int = Field(ge=1, le=8)
    max_concurrent_rpcs: int = Field(ge=1, le=10_000)  # больше -> сразу RESOURCE_EXHAUSTED, а не растущая очередь
    max_text_chars: int = Field(ge=1, le=1_000_000)
    grpc_max_message_mb: int = Field(ge=1, le=64)
    warmup_on_start: bool
    graceful_shutdown_s: float = Field(ge=0, le=60)

    @model_validator(mode="after")
    def _text_fits_a_message(self) -> Self:
        # Текст, который сервис принимает, должен ещё и помещаться в одно gRPC-сообщение: иначе его отвергнет
        # транспорт (RESOURCE_EXHAUSTED) раньше, чем max_text_chars успеет ответить INVALID_ARGUMENT. Худший случай:
        # 4 байта UTF-8 на символ.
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

"""Composition root: единственное место, которое знает реализации и связывает их (architecture.md §4, host).

Время жизни: одна модель на процесс (загружается один раз, секунды), её пул потоков inference закрывается
при остановке. Прогрев: размерность модели должна равняться ``model.expected_dims`` (маппинг индекса), а при
``server.warmup_on_start`` до приёма запросов выполняется один inference (нет "холодного" первого запроса).
"""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from wse_embedding_service.business.embed.embedding_service import EmbeddingService
from wse_embedding_service.domain.embedding import TextLimits
from wse_embedding_service.domain.errors import ModelMismatchError
from wse_embedding_service.host.settings import EmbeddingServiceSettings
from wse_embedding_service.integration.model.sentence_transformer_model import ModelOptions, SentenceTransformerModel

_log = logging.getLogger(__name__)
WARMUP_TEXT = "Elasticsearch is a search engine"


def model_options(settings: EmbeddingServiceSettings) -> ModelOptions:
    model = settings.model
    return ModelOptions(
        name=model.name,
        revision=model.revision,
        device=model.device.value,
        normalize=model.normalize,
        max_seq_length=model.max_seq_length,
        torch_threads=model.torch_threads,
        inference_workers=settings.server.inference_workers,
    )


@asynccontextmanager
async def build_embedding_service(settings: EmbeddingServiceSettings) -> AsyncIterator[EmbeddingService]:
    started = time.perf_counter()
    model = await asyncio.to_thread(SentenceTransformerModel.load, model_options(settings))
    try:
        if model.dims != settings.model.expected_dims:
            raise ModelMismatchError(
                f"{model.name} returns {model.dims} dimensions, model.expected_dims is {settings.model.expected_dims}"
            )
        service = EmbeddingService(model, TextLimits(max_chars=settings.server.max_text_chars))
        await warmup(service, enabled=settings.server.warmup_on_start)
        _log.info("model ready", extra={"dims": model.dims, "ms": round((time.perf_counter() - started) * 1000)})
        yield service
    finally:
        model.close()


async def warmup(service: EmbeddingService, *, enabled: bool) -> None:
    if not enabled:
        return
    started = time.perf_counter()
    embedding = await service.embed(WARMUP_TEXT)
    _log.info(
        "warmup inference",
        extra={"ms": round((time.perf_counter() - started) * 1000, 1), "norm": round(embedding.norm, 4)},
    )

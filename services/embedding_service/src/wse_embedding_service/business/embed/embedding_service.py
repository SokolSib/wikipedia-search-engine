"""``Embed(text) -> vector``: проверить текст, вызвать модель, проверить вектор.

Текст эмбеддится как есть (без приведения к нижнему регистру и очистки): документы и запросы должны пройти один путь,
чтобы попасть в одно векторное пространство (урок 5), а что эмбеддить, решает вызывающий (indexer: title + lead,
D-go4-1). Вход длиннее окна модели модель обрезает сама (``model.max_seq_length`` токенов); ``max_chars`` лишь
защищает сервис от огромных запросов.
"""

from __future__ import annotations

import logging
import time

from wse_embedding_service.domain.embedding import Embedding, TextLimits
from wse_embedding_service.domain.errors import InferenceError, InvalidTextError
from wse_embedding_service.integration.abstractions import EmbeddingModel

_log = logging.getLogger(__name__)


class EmbeddingService:
    def __init__(self, model: EmbeddingModel, limits: TextLimits) -> None:
        self._model = model
        self._limits = limits

    @property
    def dims(self) -> int:
        return self._model.dims

    async def embed(self, text: str) -> Embedding:
        if not text.strip():
            raise InvalidTextError("text is empty")
        if len(text) > self._limits.max_chars:
            raise InvalidTextError(f"text is {len(text)} characters, the limit is {self._limits.max_chars}")
        started = time.perf_counter()
        try:
            vector = await self._model.encode(text)
        except Exception as exc:  # сбои torch / токенизатора выходят наружу как INTERNAL со строкой в логе
            raise InferenceError(f"{self._model.name} failed: {exc}") from exc
        embedding = Embedding(tuple(vector))
        if embedding.dims != self._model.dims:
            raise InferenceError(f"{self._model.name} returned {embedding.dims} values, expected {self._model.dims}")
        if not embedding.is_finite():
            raise InferenceError(f"{self._model.name} returned NaN or infinity")
        _log.debug(
            "embedded",
            extra={"chars": len(text), "dims": embedding.dims, "ms": round((time.perf_counter() - started) * 1000, 1)},
        )
        return embedding

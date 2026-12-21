"""``Embed(text) -> vector``: validate the text, call the model, check the vector.

The text is embedded as given (no lowercasing or cleaning): documents and queries must pass the same path to land in
one vector space (lesson 5), and what to embed is the caller's decision (indexer: title + lead, D-go4-1). Input longer
than the model window is truncated by the model itself (``model.max_seq_length`` tokens); ``max_chars`` only protects
the service from huge requests.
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
        except Exception as exc:  # torch / tokenizer failures surface as INTERNAL with a log line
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

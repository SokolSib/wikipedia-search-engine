"""Фейки портов integration (in-memory, детерминированные): в unit-тестах модель не скачивается."""

from __future__ import annotations

import hashlib
import math
from collections.abc import Sequence
from dataclasses import dataclass, field

from wse_embedding_service.domain.embedding import Embedding


def fake_vector(text: str, dims: int = 384) -> list[float]:
    """Детерминированный единичный вектор, выведенный из текста."""
    seed = hashlib.sha256(text.encode()).digest()
    raw = [((seed[i % len(seed)] + i) % 17) - 8.0 for i in range(dims)]
    norm = math.sqrt(sum(value * value for value in raw)) or 1.0
    return [value / norm for value in raw]


@dataclass
class FakeModel:
    dims: int = 384
    name: str = "fake/model"
    returns: list[float] | None = None  # фиксированный ответ (не тот размер, NaN, ...)
    error: Exception | None = None
    calls: list[str] = field(default_factory=list)

    async def encode(self, text: str) -> Sequence[float]:
        self.calls.append(text)
        if self.error is not None:
            raise self.error
        return self.returns if self.returns is not None else fake_vector(text, self.dims)


@dataclass
class FakeEmbedder:
    """``TextEmbedder`` для тестов API: бизнес-ошибки бросаются по требованию."""

    dims: int = 384
    error: Exception | None = None

    async def embed(self, text: str) -> Embedding:
        if self.error is not None:
            raise self.error
        return Embedding(tuple(fake_vector(text, self.dims)))

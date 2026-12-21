"""Embedding — кортеж float фиксированного размера; его длина — размерность модели (384 для all-MiniLM-L6-v2)."""

from __future__ import annotations

import math
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Embedding:
    vector: tuple[float, ...]

    @property
    def dims(self) -> int:
        return len(self.vector)

    @property
    def norm(self) -> float:
        return math.sqrt(math.fsum(value * value for value in self.vector))

    def is_finite(self) -> bool:
        return all(math.isfinite(value) for value in self.vector)


@dataclass(frozen=True, slots=True)
class TextLimits:
    max_chars: int  # вход длиннее отклоняется, не обрезается: каким быть тексту, решает вызывающий (indexer: D-go4-1)

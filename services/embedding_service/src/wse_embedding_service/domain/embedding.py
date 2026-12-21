"""An embedding is a fixed-size tuple of floats; its length is the model dimension (384 for all-MiniLM-L6-v2)."""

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
    max_chars: int  # longer input is rejected, not cut: the caller decides what the text is (indexer: D-go4-1)

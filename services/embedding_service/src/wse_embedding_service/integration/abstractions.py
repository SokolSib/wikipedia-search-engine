"""Ports of the integration layer. Business code sees only these protocols."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Protocol


class EmbeddingModel(Protocol):
    @property
    def name(self) -> str: ...

    @property
    def dims(self) -> int:
        """Size of every vector the model returns."""
        ...

    async def encode(self, text: str) -> Sequence[float]:
        """One vector for one text. CPU-bound work runs off the event loop."""
        ...

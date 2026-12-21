"""Порты слоя integration. Бизнес-код видит только эти протоколы."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Protocol


class EmbeddingModel(Protocol):
    @property
    def name(self) -> str: ...

    @property
    def dims(self) -> int:
        """Размер любого вектора, который возвращает модель."""
        ...

    async def encode(self, text: str) -> Sequence[float]:
        """Один вектор на один текст. CPU-bound работа выполняется вне event loop."""
        ...

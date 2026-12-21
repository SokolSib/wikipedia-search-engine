"""Протоколы бизнес-сервисов (слой api зависит от них, а не от реализаций)."""

from __future__ import annotations

from typing import Protocol

from wse_embedding_service.domain.embedding import Embedding


class TextEmbedder(Protocol):
    @property
    def dims(self) -> int: ...

    async def embed(self, text: str) -> Embedding:
        """Бросает ``InvalidTextError`` на пустой или слишком длинный текст, ``InferenceError`` при сбое модели."""
        ...

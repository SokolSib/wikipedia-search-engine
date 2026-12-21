"""Protocols of the business services (the api layer depends on these, not on implementations)."""

from __future__ import annotations

from typing import Protocol

from wse_embedding_service.domain.embedding import Embedding


class TextEmbedder(Protocol):
    @property
    def dims(self) -> int: ...

    async def embed(self, text: str) -> Embedding:
        """Raises ``InvalidTextError`` for empty or too long text, ``InferenceError`` when the model fails."""
        ...

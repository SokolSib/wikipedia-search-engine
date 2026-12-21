"""Ошибки сервиса. Слой gRPC отображает их в коды статусов в одном месте (api/grpc/servicer.py)."""

from __future__ import annotations


class EmbeddingServiceError(Exception):
    """Базовая ошибка embedding-service."""


class InvalidTextError(EmbeddingServiceError):
    """Текст пустой или длиннее ``server.max_text_chars`` -> ``INVALID_ARGUMENT``."""


class InferenceError(EmbeddingServiceError):
    """Сбой модели, или она вернула вектор не того размера либо с NaN/inf -> ``INTERNAL``."""


class ModelMismatchError(EmbeddingServiceError):
    """На старте: размерность модели отличается от ``model.expected_dims`` (маппинг индекса) -> старт падает."""

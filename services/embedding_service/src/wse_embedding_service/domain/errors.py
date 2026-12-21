"""Errors of the service. The gRPC layer maps them to status codes in one place (api/grpc/servicer.py)."""

from __future__ import annotations


class EmbeddingServiceError(Exception):
    """Base error of embedding-service."""


class InvalidTextError(EmbeddingServiceError):
    """Empty text or longer than ``server.max_text_chars`` -> ``INVALID_ARGUMENT``."""


class InferenceError(EmbeddingServiceError):
    """The model failed or returned a vector of the wrong size or with NaN/inf -> ``INTERNAL``."""


class ModelMismatchError(EmbeddingServiceError):
    """At start: the model dimension differs from ``model.expected_dims`` (the index mapping) -> the start fails."""

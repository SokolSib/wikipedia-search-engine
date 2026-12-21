"""Search errors. ``api`` maps each one to an HTTP status and a stable ``error.code`` (analysis D-go3-6)."""

from __future__ import annotations


class SearchError(Exception):
    """Base class: the request cannot be answered."""


class InvalidQueryError(SearchError):
    """The query is empty after normalization, too long, has too many terms, or uses disabled debug parameters (422)."""


class ResultWindowExceededError(SearchError):
    """``from + size`` is beyond the result window Elasticsearch allows (400)."""


class SearchUnavailableError(SearchError):
    """Elasticsearch cannot be reached (503)."""


class IndexUnavailableError(SearchError):
    """The alias does not exist yet (the indexer has not run) (503)."""


class SearchTimeoutError(SearchError):
    """Elasticsearch did not answer within the time budget, or answered with ``timed_out`` (504)."""


class SearchBackendError(SearchError):
    """Elasticsearch answered with an error (502)."""


class EmbeddingUnavailableError(SearchError):
    """embedding-service cannot be reached or is overloaded: no vector for the query (503)."""


class EmbeddingTimeoutError(SearchError):
    """embedding-service did not answer within ``embedding.timeout_ms`` (504)."""


class EmbeddingBackendError(SearchError):
    """embedding-service rejected the query or returned a vector of the wrong size (502)."""

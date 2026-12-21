"""Indexer errors: each one ends the run (exit code 1); the alias keeps pointing at the previous index."""

from __future__ import annotations


class IndexerError(Exception):
    """The run cannot continue."""


class IndexerBusyError(IndexerError):
    """Another indexer run holds the lock: two runs would race for the version number and the alias."""


class AliasTakenError(IndexerError):
    """A concrete index (not an alias) already uses the alias name, e.g. created by hand with ``PUT wiki_pages``."""


class IndexBuildError(IndexerError):
    """The new index is incomplete (bulk failures, count mismatch, not ready, schema lost): it is deleted, the alias is untouched."""


class AliasSwitchRejectedError(IndexerError):
    """Elasticsearch rejected the atomic alias switch (e.g. the alias moved since the run started): nothing changed."""


class SearchIndexUnavailableError(IndexerError):
    """Elasticsearch cannot be reached or answered with an unexpected error."""


class EmbeddingUnavailableError(IndexerError):
    """embedding-service cannot be reached, is not ready in time or did not answer within the timeout."""


class EmbeddingError(IndexerError):
    """embedding-service rejected the text or failed, or the vector has the wrong size (model != mapping)."""

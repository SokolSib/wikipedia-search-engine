"""What the indexer reads (a stored page) and what it writes (a search document)."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class SourcePage:
    """A row of ``pages``: HTML is the source of truth and never leaves PostgreSQL (course constraint 2)."""

    id: int
    url: str
    title: str | None  # h1 text stored by the crawler: fallback only, the indexer extracts the title itself
    html: str


@dataclass(frozen=True, slots=True)
class IndexDocument:
    """Document of index ``wiki_pages`` — exactly the fields of the assignment (``_id`` = ``id``)."""

    id: int
    url: str
    title: str
    body: str


@dataclass(frozen=True, slots=True)
class BulkFailure:
    doc_id: int
    reason: str


@dataclass(frozen=True, slots=True)
class BulkResult:
    indexed: int
    failures: tuple[BulkFailure, ...] = ()

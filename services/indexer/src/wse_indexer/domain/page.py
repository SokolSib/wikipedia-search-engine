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
class DocumentDraft:
    """A document before its vector: the text fields and the text the embedding service turns into the vector."""

    id: int
    url: str
    title: str
    body: str
    embedding_text: str


@dataclass(frozen=True, slots=True)
class IndexDocument:
    """Document of index ``wiki_pages`` — exactly the fields of the assignment (``_id`` = ``id``)."""

    id: int
    url: str
    title: str
    body: str
    embedding: tuple[float, ...]  # from embedding-service over gRPC (HW Embedding Service); the indexer has no model

    @classmethod
    def of(cls, draft: DocumentDraft, embedding: tuple[float, ...]) -> IndexDocument:
        return cls(id=draft.id, url=draft.url, title=draft.title, body=draft.body, embedding=embedding)


@dataclass(frozen=True, slots=True)
class BulkFailure:
    doc_id: int
    reason: str


@dataclass(frozen=True, slots=True)
class BulkResult:
    indexed: int
    failures: tuple[BulkFailure, ...] = ()

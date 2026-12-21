"""Outcome of an indexer run: what was read, indexed, skipped (and why) and which index serves the alias now."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from enum import StrEnum

from wse_indexer.domain.page import BulkFailure

MAX_FAILURES_IN_SUMMARY = 10


class SkipReason(StrEnum):
    """Why a stored page did not become a document (logged per page, counted in the report)."""

    NO_CONTENT = "no_content"  # body.content_selector not found in the HTML
    EMPTY_BODY = "empty_body"  # nothing left after cleaning
    NO_TITLE = "no_title"  # neither h1#firstHeading nor pages.title


@dataclass(slots=True)
class IndexReport:
    alias: str
    index: str = ""  # physical index built by this run: <alias>_v<N>
    previous: list[str] = field(default_factory=list)  # indices the alias pointed to before
    read: int = 0
    indexed: int = 0
    skipped: Counter[SkipReason] = field(default_factory=Counter)
    failures: list[BulkFailure] = field(default_factory=list)
    bulk_requests: int = 0
    embedded: int = 0  # Embed calls to embedding-service (one per document)
    embedded_from_body: int = 0  # pages without a lead paragraph: the vector is made from the start of the body
    embedding_s: float = 0.0  # time spent waiting for vectors
    title_mismatches: int = 0  # h1 differs from pages.title: the crawler and indexer parsers drifted apart
    deleted_versions: list[str] = field(default_factory=list)
    switch_sent: bool = False  # the _aliases request went out: interrupted from here on, its outcome is unknown
    switched: bool = False
    duration_s: float = 0.0

    def summary(self) -> dict[str, object]:
        return {
            "alias": self.alias,
            "index": self.index,
            "previous": self.previous,
            "switched": self.switched,
            "read": self.read,
            "indexed": self.indexed,
            "skipped": {reason.value: count for reason, count in sorted(self.skipped.items())},
            "failed": len(self.failures),
            "failures": [{"id": f.doc_id, "reason": f.reason} for f in self.failures[:MAX_FAILURES_IN_SUMMARY]],
            "bulk_requests": self.bulk_requests,
            "embedded": self.embedded,
            "embedded_from_body": self.embedded_from_body,
            "embedding_s": round(self.embedding_s, 2),
            "title_mismatches": self.title_mismatches,
            "deleted_versions": self.deleted_versions,
            "duration_s": round(self.duration_s, 2),
        }

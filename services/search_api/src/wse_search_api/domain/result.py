"""What a search returns: ranked hits (title, url, raw BM25 score — not normalized to 0..1) and the page."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True, slots=True)
class SearchHit:
    title: str
    url: str
    score: float
    explanation: dict[str, Any] | None = None  # only with explain (debug)


@dataclass(frozen=True, slots=True)
class SearchPage:
    """One answer of the search index."""

    hits: tuple[SearchHit, ...]
    total: int
    took_ms: int


@dataclass(frozen=True, slots=True)
class SearchResult:
    hits: tuple[SearchHit, ...]
    total: int
    offset: int
    size: int


@dataclass(frozen=True, slots=True)
class Readiness:
    """``checks``: name -> "ok" or the reason it is not ready."""

    checks: dict[str, str]

    @property
    def ready(self) -> bool:
        return all(value == "ok" for value in self.checks.values())


@dataclass(frozen=True, slots=True)
class RankedResult:
    """Answer of ``/semantic`` and ``/hybrid``: the top ``k`` hits by score, no paging."""

    hits: tuple[SearchHit, ...]
    k: int

"""Search-box suggestions (``GET /suggest``, go 6): articles whose title starts like the query, and a spelling fix.

Suggestions are a convenience of the web UI, not a course assignment: they read only ``title`` and ``body`` of the index
(course constraint 3) and never call embedding-service (a vector per keystroke is too expensive, D-go6-15 A).
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum


class CorrectionField(StrEnum):
    TITLE = "title"
    BODY = "body"  # a richer vocabulary: words of the articles, not only of their titles


@dataclass(frozen=True, slots=True)
class SuggestParams:
    correction_field: CorrectionField = CorrectionField.BODY
    max_edits: int = 2  # Elasticsearch term suggester: 1 or 2


@dataclass(frozen=True, slots=True)
class SuggestedArticle:
    title: str
    url: str


@dataclass(frozen=True, slots=True)
class TermCorrection:
    """A word of the query (``offset``/``length`` in the text sent to Elasticsearch) and its best replacement."""

    offset: int
    length: int
    text: str


@dataclass(frozen=True, slots=True)
class SuggestPage:
    """One answer of the search index for a suggestion request."""

    articles: tuple[SuggestedArticle, ...]
    corrections: tuple[TermCorrection, ...]
    took_ms: int


@dataclass(frozen=True, slots=True)
class Suggestions:
    articles: tuple[SuggestedArticle, ...]
    did_you_mean: str | None

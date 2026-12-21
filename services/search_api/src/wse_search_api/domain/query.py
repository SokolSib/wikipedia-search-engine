"""A search request after validation: the text, the page and the BM25 knobs (``config/search-api.yaml``, section bm25)."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

# Bounds of the BM25 knobs: the config (host/settings.py) and the debug overrides (api) share them.
MAX_BOOST = 20.0
MAX_FUZZINESS_TERMS = 32
MINIMUM_SHOULD_MATCH_PATTERN = r"^(|-?[0-9]{1,3}%?)$"  # "" = off; "2", "-1", "75%"
FUZZINESS_PATTERN = r"^(|AUTO|[0-2])$"  # "" = off


class MultiMatchType(StrEnum):
    BEST_FIELDS = "best_fields"  # Elasticsearch default = the assignment
    MOST_FIELDS = "most_fields"
    CROSS_FIELDS = "cross_fields"


class Operator(StrEnum):
    OR = "or"  # Elasticsearch default = the assignment
    AND = "and"


@dataclass(frozen=True, slots=True)
class Bm25Params:
    """Defaults are the assignment query ``multi_match`` over ``title^3, body^1`` (owner decision D-go3-4 A).

    Empty ``minimum_should_match`` / ``fuzziness`` and zero ``phrase_boost`` mean "not sent to Elasticsearch".
    """

    title_boost: float = 3.0
    body_boost: float = 1.0
    type: MultiMatchType = MultiMatchType.BEST_FIELDS
    tie_breaker: float = 0.0
    operator: Operator = Operator.OR
    minimum_should_match: str = ""
    fuzziness: str = ""
    fuzziness_max_terms: int = 2  # lesson 4: fuzziness is expensive, only for short queries
    phrase_boost: float = 0.0


@dataclass(frozen=True, slots=True)
class SearchQuery:
    text: str  # normalized, non-empty
    offset: int
    size: int
    params: Bm25Params
    explain: bool = False

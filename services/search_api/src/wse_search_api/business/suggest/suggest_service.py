"""Suggestions for the search box (``GET /suggest``, D-go6-15 A): articles by title prefix and "did you mean".

A query shorter than ``suggest.min_chars`` is answered empty without Elasticsearch: the box asks on every keystroke.
The spelling fix is offered only when no article matches — while a word is being typed its prefix is "missing" from
the index and would otherwise be "corrected" to some other word.
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass

from wse_search_api.business.search.normalizer import normalize_query
from wse_search_api.business.search.search_service import LOGGED_QUERY_CHARS
from wse_search_api.business.search.validation import validated_text
from wse_search_api.business.suggest.corrections import apply_corrections
from wse_search_api.business.suggest.suggest_query_builder import build_suggest_body
from wse_search_api.domain.errors import InvalidQueryError
from wse_search_api.domain.suggestion import Suggestions, SuggestParams
from wse_search_api.integration.abstractions import SearchIndex

_log = logging.getLogger(__name__)
EMPTY = Suggestions(articles=(), did_you_mean=None)


@dataclass(frozen=True, slots=True)
class SuggestLimits:
    max_query_chars: int = 256
    max_query_terms: int = 32
    min_chars: int = 2
    default_size: int = 5
    max_size: int = 10
    timeout_ms: int = 500  # "timeout" of the _search body


class WikiSuggestService:
    def __init__(self, index: SearchIndex, *, limits: SuggestLimits, params: SuggestParams) -> None:
        self._index = index
        self._limits = limits
        self._params = params

    async def suggest(self, text: str, *, size: int | None) -> Suggestions:
        limits = self._limits
        count = limits.default_size if size is None else size
        if not 1 <= count <= limits.max_size:
            raise InvalidQueryError(f"size must be between 1 and {limits.max_size}")
        started = time.perf_counter()
        if len(normalize_query(text)) < limits.min_chars:
            return EMPTY
        query = validated_text(text, max_chars=limits.max_query_chars, max_terms=limits.max_query_terms)
        typing = not text[-1:].isspace()  # the box sends "q " once the last word is finished
        page = await self._index.suggest(
            build_suggest_body(query, size=count, params=self._params, timeout_ms=limits.timeout_ms)
        )
        fix = None if page.articles else apply_corrections(query, page.corrections, last_word_typing=typing)
        _log.info(
            "suggest",
            extra={
                "q": query[:LOGGED_QUERY_CHARS],
                "articles": len(page.articles),
                "did_you_mean": fix is not None,
                "es_took_ms": page.took_ms,
                "took_ms": round((time.perf_counter() - started) * 1000, 1),
            },
        )
        return Suggestions(articles=page.articles, did_you_mean=fix)

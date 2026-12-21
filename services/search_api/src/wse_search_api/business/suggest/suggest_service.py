"""Подсказки для поисковой строки (``GET /suggest``, D-go6-15 A): статьи по префиксу заголовка и "did you mean".

На запрос короче ``suggest.min_chars`` отвечаем пусто без Elasticsearch: строка шлёт запрос на каждое нажатие.
Исправление опечаток предлагается, только если ни одна статья не подошла — пока слово набирается, его префикс
"missing" в индексе и иначе был бы "исправлен" на какое-то другое слово.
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
    timeout_ms: int = 500  # "timeout" в теле _search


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
        typing = not text[-1:].isspace()  # строка шлёт "q ", когда последнее слово дописано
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

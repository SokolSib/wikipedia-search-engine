"""Тело ``_search`` для ``/suggest``: одно обращение и за статьями, и за исправлением опечаток.

Статьи: ``match_bool_prefix`` по ``title`` с ``operator: and`` — каждое слово запроса, последнее как префикс
(пользователь его ещё набирает). Исправление: term suggester в ``suggest_mode: missing`` меняет только слова,
которых нет в индексе, так что правильный запрос никогда не "исправляется".
"""

from __future__ import annotations

from typing import Any

from wse_search_api.domain.suggestion import SuggestParams

CORRECTION = "did_you_mean"  # имя подсказки в теле запроса и в ответе
TITLE_FIELD = "title"


def build_suggest_body(text: str, *, size: int, params: SuggestParams, timeout_ms: int) -> dict[str, Any]:
    return {
        "size": size,
        "_source": ["title", "url"],
        "track_total_hits": False,
        "timeout": f"{timeout_ms}ms",
        "query": {"match_bool_prefix": {TITLE_FIELD: {"query": text, "operator": "and"}}},
        "suggest": {
            "text": text,
            CORRECTION: {
                "term": {
                    "field": str(params.correction_field),
                    "suggest_mode": "missing",
                    "max_edits": params.max_edits,
                    "size": 1,
                }
            },
        },
    }

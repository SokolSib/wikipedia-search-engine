"""The ``_search`` body of ``/suggest``: one round trip for both the articles and the spelling fix.

Articles: ``match_bool_prefix`` on ``title`` with ``operator: and`` — every word of the query, the last one as a prefix
(the user is still typing it). The fix: the term suggester in ``suggest_mode: missing`` changes only words absent from
the index, so a correct query is never "corrected".
"""

from __future__ import annotations

from typing import Any

from wse_search_api.domain.suggestion import SuggestParams

CORRECTION = "did_you_mean"  # name of the suggestion in the body and in the answer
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

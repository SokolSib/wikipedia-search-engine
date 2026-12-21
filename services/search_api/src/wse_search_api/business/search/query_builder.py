"""Builds the Elasticsearch ``_search`` body: a pure function, unit-tested without Elasticsearch (lesson 4).

With ``Bm25Params()`` (dataclass defaults) the query is exactly the one of the assignment; the shipped config adds
``minimum_should_match: 75%`` (D33)::

    {"multi_match": {"query": "...", "fields": ["title^3", "body^1"], "type": "best_fields"}}

Other ``multi_match`` options are added only when they differ from the Elasticsearch defaults. ``phrase_boost > 0``
wraps it in ``bool`` with a ``match_phrase`` on the title as an optional ``should`` clause.
"""

from __future__ import annotations

from typing import Any

from wse_search_api.business.search.normalizer import count_terms
from wse_search_api.domain.query import Bm25Params, MultiMatchType, Operator, SearchQuery

TITLE_FIELD = "title"
BODY_FIELD = "body"
ID_FIELD = "id"
URL_FIELD = "url"
SOURCE_FIELDS = (TITLE_FIELD, URL_FIELD)  # body is never returned: not needed, and it is the heavy field


def build_search_body(query: SearchQuery, *, timeout_ms: int) -> dict[str, Any]:
    body: dict[str, Any] = {
        "query": build_query(query.text, query.params),
        "from": query.offset,
        "size": query.size,
        "timeout": f"{timeout_ms}ms",
        # Equal scores are frequent (three hits of 8.61 on a 4-word query): the id makes pages stable.
        "sort": [{"_score": {"order": "desc"}}, {ID_FIELD: {"order": "asc"}}],
        "track_scores": True,
        "_source": list(SOURCE_FIELDS),
    }
    if query.explain:
        body["explain"] = True
    return body


def build_query(text: str, params: Bm25Params) -> dict[str, Any]:
    multi_match: dict[str, Any] = {
        "query": text,
        "fields": [_boosted(TITLE_FIELD, params.title_boost), _boosted(BODY_FIELD, params.body_boost)],
        "type": params.type.value,
    }
    if params.tie_breaker and params.type is not MultiMatchType.MOST_FIELDS:  # most_fields sums, no tie breaker
        multi_match["tie_breaker"] = params.tie_breaker
    if params.operator is not Operator.OR:
        multi_match["operator"] = params.operator.value
    if params.minimum_should_match:
        multi_match["minimum_should_match"] = params.minimum_should_match
    if params.fuzziness and _fuzziness_applies(text, params):
        multi_match["fuzziness"] = params.fuzziness
    query: dict[str, Any] = {"multi_match": multi_match}
    if params.phrase_boost > 0:
        phrase = {"match_phrase": {TITLE_FIELD: {"query": text, "boost": params.phrase_boost}}}
        query = {"bool": {"must": [query], "should": [phrase]}}
    return query


def _fuzziness_applies(text: str, params: Bm25Params) -> bool:
    # cross_fields does not support fuzziness in Elasticsearch: the request would fail.
    return params.type is not MultiMatchType.CROSS_FIELDS and count_terms(text) <= params.fuzziness_max_terms


def _boosted(field: str, boost: float) -> str:
    return f"{field}^{boost:g}"

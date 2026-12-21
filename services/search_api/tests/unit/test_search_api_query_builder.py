"""Normalization and the Elasticsearch query: pure functions, no Elasticsearch (lesson 4 checklist)."""

from __future__ import annotations

import dataclasses

import pytest
from wse_contracts.index_schema import FIELDS
from wse_search_api.business.search import query_builder
from wse_search_api.business.search.normalizer import count_terms, normalize_query
from wse_search_api.business.search.query_builder import build_query, build_search_body
from wse_search_api.domain.query import Bm25Params, MultiMatchType, Operator, SearchQuery


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("  distributed   systems ", "distributed systems"),
        ("a\tb\nc\r\nd", "a b c d"),
        ("x\x00y\x1fz\u2028w", "x y z w"),  # control characters and line separators become spaces
        ("co\u00adoperation", "cooperation"),  # format characters (soft hyphen, zero width) are removed: no word split
        ("zero\u200bwidth", "zerowidth"),
        ("Cafe\u0301", "Café"),  # NFC
        ("   ", ""),
        ("C# .NET", "C# .NET"),  # case and punctuation stay with the analyzer
    ],
)
def test_normalize_query(raw: str, expected: str) -> None:
    assert normalize_query(raw) == expected


@pytest.mark.parametrize(
    ("text", "terms"),
    [
        ("how search engines work", 4),
        ("a-b-c-d-e-f", 6),  # the standard analyzer splits on hyphens: the limit must not be bypassed
        ("计算机科学历史", 7),  # one token per Han character
        ("C# .NET", 2),
        ("snake_case", 1),
        ("हिन्दी भाषा", 2),  # Devanagari vowel signs and virama (M*) are inside the word, not separators
        ("مَكْتَبَةٌ عَرَبِيَّةٌ", 2),  # Arabic harakat (Mn)
    ],
)
def test_count_terms_like_the_standard_analyzer(text: str, terms: int) -> None:
    assert count_terms(text) == terms


def test_hyphen_joined_query_does_not_get_fuzziness() -> None:
    query = build_query("a-b-c", dataclasses.replace(Bm25Params(), fuzziness="AUTO"))
    assert "fuzziness" not in query["multi_match"]


def test_default_query_is_exactly_the_assignment() -> None:
    assert build_query("distributed systems", Bm25Params()) == {
        "multi_match": {"query": "distributed systems", "fields": ["title^3", "body^1"], "type": "best_fields"}
    }


def test_search_body_pages_sorts_stably_and_returns_only_title_and_url() -> None:
    body = build_search_body(SearchQuery("q", offset=20, size=10, params=Bm25Params()), timeout_ms=500)
    assert body["from"] == 20
    assert body["size"] == 10
    assert body["timeout"] == "500ms"
    assert body["sort"] == [{"_score": {"order": "desc"}}, {"id": {"order": "asc"}}]
    assert body["track_scores"] is True
    assert body["_source"] == ["title", "url"]
    assert "explain" not in body


def test_explain_is_sent_only_when_asked() -> None:
    body = build_search_body(SearchQuery("q", 0, 10, Bm25Params(), explain=True), timeout_ms=500)
    assert body["explain"] is True


def test_non_default_options_are_added() -> None:
    params = Bm25Params(
        title_boost=5,
        body_boost=0.5,
        tie_breaker=0.3,
        operator=Operator.AND,
        minimum_should_match="75%",
        fuzziness="AUTO",
    )
    assert build_query("elasticsearh", params)["multi_match"] == {
        "query": "elasticsearh",
        "fields": ["title^5", "body^0.5"],
        "type": "best_fields",
        "tie_breaker": 0.3,
        "operator": "and",
        "minimum_should_match": "75%",
        "fuzziness": "AUTO",
    }


def test_fuzziness_only_for_short_queries() -> None:
    params = Bm25Params(fuzziness="AUTO", fuzziness_max_terms=2)
    assert "fuzziness" in build_query("open source", params)["multi_match"]
    assert "fuzziness" not in build_query("open source license", params)["multi_match"]


def test_fuzziness_is_never_sent_with_cross_fields() -> None:
    params = Bm25Params(fuzziness="AUTO", type=MultiMatchType.CROSS_FIELDS)
    assert "fuzziness" not in build_query("lucene", params)["multi_match"]


def test_tie_breaker_is_not_sent_with_most_fields() -> None:
    params = Bm25Params(tie_breaker=0.3, type=MultiMatchType.MOST_FIELDS)
    assert "tie_breaker" not in build_query("lucene", params)["multi_match"]


def test_phrase_boost_adds_an_optional_title_phrase() -> None:
    query = build_query("search engine", Bm25Params(phrase_boost=2))
    assert query["bool"]["must"] == [build_query("search engine", Bm25Params())]
    assert query["bool"]["should"] == [{"match_phrase": {"title": {"query": "search engine", "boost": 2}}}]


def test_field_names_belong_to_the_index_contract() -> None:
    used = {query_builder.TITLE_FIELD, query_builder.BODY_FIELD, query_builder.ID_FIELD, query_builder.URL_FIELD}
    assert used <= set(FIELDS)


def test_empty_minimum_should_match_is_not_sent() -> None:
    query = build_query("a b", dataclasses.replace(Bm25Params(), minimum_should_match=""))
    assert "minimum_should_match" not in query["multi_match"]

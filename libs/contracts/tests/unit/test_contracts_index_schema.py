"""Index ``wiki_pages``: the mapping of the assignment, strict, versions ``<alias>_v<N>``."""

from __future__ import annotations

import pytest
from wse_contracts.index_schema import (
    ALIAS,
    TEXT_ANALYZER,
    Analyzer,
    IndexOptions,
    build_index_body,
    parse_version,
    version_name,
)


def test_default_mapping_is_the_assignment() -> None:
    body = build_index_body(IndexOptions())
    properties = body["mappings"]["properties"]

    assert ALIAS == "wiki_pages"
    assert {name: spec["type"] for name, spec in properties.items()} == {
        "id": "long",
        "url": "keyword",
        "title": "text",
        "body": "text",
    }
    assert properties["title"]["analyzer"] == properties["body"]["analyzer"] == "standard"
    assert body["mappings"]["dynamic"] == "strict"  # no html or other field can slip in
    assert "analysis" not in body["settings"]


def test_single_node_settings_and_own_bm25_per_field() -> None:
    settings = build_index_body(IndexOptions(bm25_k1=1.4, bm25_b=0.6, title_bm25_b=0.3))["settings"]

    assert (settings["number_of_shards"], settings["number_of_replicas"]) == (1, 0)
    assert settings["similarity"]["wse_bm25_title"] == {"type": "BM25", "k1": 1.4, "b": 0.3}
    assert settings["similarity"]["wse_bm25_body"] == {"type": "BM25", "k1": 1.4, "b": 0.6}


def test_english_declares_the_custom_analyzer() -> None:
    body = build_index_body(IndexOptions(analyzer=Analyzer.ENGLISH))
    chain = body["settings"]["analysis"]["analyzer"][TEXT_ANALYZER]["filter"]

    assert chain == ["wse_english_possessive", "lowercase", "wse_english_stop", "wse_english_stemmer"]
    assert body["mappings"]["properties"]["body"]["analyzer"] == TEXT_ANALYZER


def test_synonyms_go_after_lowercase() -> None:
    body = build_index_body(IndexOptions(synonyms=("ES, Elasticsearch",)))
    analysis = body["settings"]["analysis"]

    assert analysis["analyzer"][TEXT_ANALYZER]["filter"] == ["lowercase", "wse_synonyms"]
    assert analysis["filter"]["wse_synonyms"]["synonyms"] == ["ES, Elasticsearch"]


@pytest.mark.parametrize(
    ("index", "version"),
    [
        ("wiki_pages_v1", 1),
        ("wiki_pages_v12", 12),
        ("wiki_pages", None),
        ("wiki_pages_v0", None),
        ("wiki_pages_v1x", None),
        ("other_v1", None),
        ("wiki_pages_v_1", None),
    ],
)
def test_parse_version(index: str, version: int | None) -> None:
    assert parse_version("wiki_pages", index) == version


def test_version_name_round_trip() -> None:
    assert parse_version(ALIAS, version_name(ALIAS, 7)) == 7

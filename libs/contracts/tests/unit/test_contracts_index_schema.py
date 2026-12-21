"""Index ``wiki_pages``: the mapping of the assignment, strict, versions ``<alias>_v<N>``."""

from __future__ import annotations

import pytest
from wse_contracts.index_schema import (
    ALIAS,
    SCHEMA_VERSION,
    TEXT_ANALYZER,
    Analyzer,
    IndexOptions,
    VectorIndexType,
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
        "embedding": "dense_vector",
    }
    assert properties["title"]["analyzer"] == properties["body"]["analyzer"] == "standard"
    assert body["mappings"]["dynamic"] == "strict"  # no html or other field can slip in
    assert "analysis" not in body["settings"]


def test_embedding_is_the_assignment_with_explicit_hnsw() -> None:
    body = build_index_body(IndexOptions())

    assert body["mappings"]["properties"]["embedding"] == {
        "type": "dense_vector",
        "dims": 384,
        "index": True,
        "similarity": "cosine",
        # Elasticsearch 9.6 would pick bbq_hnsw (binary quantization) for 384 dims; go 4 decision D-go4-4 A
        "index_options": {"type": "hnsw", "m": 16, "ef_construction": 100},
    }
    assert body["mappings"]["_meta"]["schema_version"] == SCHEMA_VERSION == 2


@pytest.mark.parametrize(
    ("index_type", "index_options"),
    [
        (VectorIndexType.INT8_HNSW, {"type": "int8_hnsw", "m": 32, "ef_construction": 200}),
        (VectorIndexType.FLAT, {"type": "flat"}),  # brute force: no graph parameters
    ],
)
def test_vector_index_options_follow_the_type(index_type: VectorIndexType, index_options: dict[str, object]) -> None:
    options = IndexOptions(vector_index_type=index_type, hnsw_m=32, hnsw_ef_construction=200, embedding_dims=8)
    embedding = build_index_body(options)["mappings"]["properties"]["embedding"]

    assert embedding["index_options"] == index_options
    assert embedding["dims"] == 8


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

"""Index ``wiki_pages``: the contract between indexer (writes) and search-api (reads).

Fields are exactly the ones of the assignment: ``id: long``, ``url: keyword``, ``title: text``, ``body: text`` and
``embedding: dense_vector`` (384, ``index: true``, ``cosine``; HW Embedding Service). HTML is never stored in Elasticsearch (course constraint 3); ``dynamic: strict``
makes an unknown field fail the bulk request instead of being mapped silently.

``ALIAS`` is what clients query; physical indices are ``<alias>_v<N>`` and the indexer switches the alias atomically
(go-2 decision D-go2-1 B). No runtime dependencies: the body is a plain ``dict`` for any Elasticsearch client.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

ALIAS = "wiki_pages"
SCHEMA_VERSION = 2  # 1: go 2 (text fields); 2: go 4 (+ embedding)
FIELDS = ("id", "url", "title", "body", "embedding")
EMBEDDING_DIMS = 384  # all-MiniLM-L6-v2 (assignment)
EMBEDDING_FIELD = "embedding"  # dense_vector of the page; search-api runs kNN on it (go 5)
HNSW_TYPES = frozenset({"hnsw", "int8_hnsw", "int4_hnsw", "bbq_hnsw"})
TEXT_ANALYZER = "wse_text"  # custom analyzer, declared only when the built-in one is not enough


class VectorIndexType(StrEnum):
    """``dense_vector.index_options.type``. Elasticsearch 9.6 quantizes by default (``bbq_hnsw`` for dims >= 384), so the
    type is always written explicitly; ``hnsw`` (float, no quantization) is the owner decision of go 4 (D-go4-4 A)."""

    HNSW = "hnsw"
    INT8_HNSW = "int8_hnsw"
    INT4_HNSW = "int4_hnsw"
    BBQ_HNSW = "bbq_hnsw"
    FLAT = "flat"


class Analyzer(StrEnum):
    STANDARD = "standard"  # owner decision go 2 (D-go2-2 A): the mapping of the assignment, no stemming
    ENGLISH = "english"  # stemming + stop words, candidate for the go 3 eval


@dataclass(frozen=True, slots=True)
class IndexOptions:
    analyzer: Analyzer = Analyzer.STANDARD
    synonyms: tuple[str, ...] = ()  # Solr format: "ES, Elasticsearch"
    bm25_k1: float = 1.2
    bm25_b: float = 0.75
    title_bm25_b: float = 0.75
    shards: int = 1
    replicas: int = 0
    refresh_interval: str = "1s"
    embedding_dims: int = EMBEDDING_DIMS
    vector_index_type: VectorIndexType = VectorIndexType.HNSW
    hnsw_m: int = 16  # Elasticsearch defaults
    hnsw_ef_construction: int = 100
    meta: dict[str, Any] = field(default_factory=dict)


def version_name(alias: str, version: int) -> str:
    return f"{alias}_v{version}"


def parse_version(alias: str, index: str) -> int | None:
    """``wiki_pages_v12`` -> 12; ``None`` for anything that is not a version of this alias."""
    match = re.fullmatch(rf"{re.escape(alias)}_v([1-9][0-9]*)", index)
    return int(match.group(1)) if match else None


def build_index_body(options: IndexOptions) -> dict[str, Any]:
    """Settings + mappings for ``indices.create``. The plain ``standard`` analyzer with no synonyms declares nothing:
    ``title`` and ``body`` are ``text`` exactly as in the assignment."""
    analysis = _analysis(options)
    analyzer = TEXT_ANALYZER if analysis else Analyzer.STANDARD.value
    settings: dict[str, Any] = {
        "number_of_shards": options.shards,
        "number_of_replicas": options.replicas,
        "refresh_interval": options.refresh_interval,
        "similarity": {
            "wse_bm25_title": {"type": "BM25", "k1": options.bm25_k1, "b": options.title_bm25_b},
            "wse_bm25_body": {"type": "BM25", "k1": options.bm25_k1, "b": options.bm25_b},
        },
    }
    if analysis:
        settings["analysis"] = analysis
    return {
        "settings": settings,
        "mappings": {
            "dynamic": "strict",
            "_meta": {"schema_version": SCHEMA_VERSION, **options.meta},
            "properties": {
                "id": {"type": "long"},
                "url": {"type": "keyword"},
                "title": {"type": "text", "analyzer": analyzer, "similarity": "wse_bm25_title"},
                "body": {"type": "text", "analyzer": analyzer, "similarity": "wse_bm25_body"},
                "embedding": _embedding(options),
            },
        },
    }


def _embedding(options: IndexOptions) -> dict[str, Any]:
    """The mapping of the assignment plus explicit ``index_options``; vectors are L2-normalized by the embedding
    service, ``cosine`` is kept as the assignment says."""
    index_options: dict[str, Any] = {"type": options.vector_index_type.value}
    if options.vector_index_type.value in HNSW_TYPES:
        index_options |= {"m": options.hnsw_m, "ef_construction": options.hnsw_ef_construction}
    return {
        "type": "dense_vector",
        "dims": options.embedding_dims,
        "index": True,
        "similarity": "cosine",
        "index_options": index_options,
    }


def _analysis(options: IndexOptions) -> dict[str, Any] | None:
    english = options.analyzer is Analyzer.ENGLISH
    if not english and not options.synonyms:
        return None
    filters: dict[str, Any] = {}
    chain: list[str] = []
    if english:
        filters["wse_english_possessive"] = {"type": "stemmer", "language": "possessive_english"}
        chain.append("wse_english_possessive")
    chain.append("lowercase")
    if options.synonyms:
        filters["wse_synonyms"] = {"type": "synonym", "synonyms": list(options.synonyms)}
        chain.append("wse_synonyms")
    if english:
        filters["wse_english_stop"] = {"type": "stop", "stopwords": "_english_"}
        filters["wse_english_stemmer"] = {"type": "stemmer", "language": "english"}
        chain += ["wse_english_stop", "wse_english_stemmer"]
    return {
        "filter": filters,
        "analyzer": {TEXT_ANALYZER: {"type": "custom", "tokenizer": "standard", "filter": chain}},
    }

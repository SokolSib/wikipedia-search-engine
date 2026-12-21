"""Индекс ``wiki_pages``: контракт между indexer (пишет) и search-api (читает).

Поля ровно из задания: ``id: long``, ``url: keyword``, ``title: text``, ``body: text`` и
``embedding: dense_vector`` (384, ``index: true``, ``cosine``; ДЗ Embedding Service). HTML никогда не хранится в
Elasticsearch (ограничение курса 3); ``dynamic: strict`` заставляет неизвестное поле ронять bulk-запрос, а не
молча попадать в mapping.

``ALIAS`` — то, к чему обращаются клиенты; физические индексы — ``<alias>_v<N>``, indexer переключает alias атомарно
(решение go-2 D-go2-1 B). Runtime-зависимостей нет: тело — обычный ``dict`` для любого клиента Elasticsearch.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

ALIAS = "wiki_pages"
SCHEMA_VERSION = 2  # 1: go 2 (текстовые поля); 2: go 4 (+ embedding)
FIELDS = ("id", "url", "title", "body", "embedding")
EMBEDDING_DIMS = 384  # all-MiniLM-L6-v2 (задание)
HNSW_TYPES = frozenset({"hnsw", "int8_hnsw", "int4_hnsw", "bbq_hnsw"})
TEXT_ANALYZER = "wse_text"  # кастомный analyzer, объявляется, только когда встроенного недостаточно


class VectorIndexType(StrEnum):
    """``dense_vector.index_options.type``. Elasticsearch 9.6 по умолчанию квантует (``bbq_hnsw`` для dims >= 384),
    поэтому тип всегда пишется явно; ``hnsw`` (float, без квантования) — решение владельца go 4 (D-go4-4 A)."""

    HNSW = "hnsw"
    INT8_HNSW = "int8_hnsw"
    INT4_HNSW = "int4_hnsw"
    BBQ_HNSW = "bbq_hnsw"
    FLAT = "flat"


class Analyzer(StrEnum):
    STANDARD = "standard"  # решение владельца go 2 (D-go2-2 A): mapping из задания, без стемминга
    ENGLISH = "english"  # стемминг + стоп-слова, кандидат для eval в go 3


@dataclass(frozen=True, slots=True)
class IndexOptions:
    analyzer: Analyzer = Analyzer.STANDARD
    synonyms: tuple[str, ...] = ()  # формат Solr: "ES, Elasticsearch"
    bm25_k1: float = 1.2
    bm25_b: float = 0.75
    title_bm25_b: float = 0.75
    shards: int = 1
    replicas: int = 0
    refresh_interval: str = "1s"
    embedding_dims: int = EMBEDDING_DIMS
    vector_index_type: VectorIndexType = VectorIndexType.HNSW
    hnsw_m: int = 16  # значения по умолчанию Elasticsearch
    hnsw_ef_construction: int = 100
    meta: dict[str, Any] = field(default_factory=dict)


def version_name(alias: str, version: int) -> str:
    return f"{alias}_v{version}"


def parse_version(alias: str, index: str) -> int | None:
    """``wiki_pages_v12`` -> 12; ``None`` для всего, что не является версией этого alias."""
    match = re.fullmatch(rf"{re.escape(alias)}_v([1-9][0-9]*)", index)
    return int(match.group(1)) if match else None


def build_index_body(options: IndexOptions) -> dict[str, Any]:
    """Settings + mappings для ``indices.create``. Простой analyzer ``standard`` без синонимов ничего не объявляет:
    ``title`` и ``body`` — ``text`` ровно как в задании."""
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
    """Mapping из задания плюс явные ``index_options``; векторы L2-нормализует embedding-сервис,
    ``cosine`` оставлен, как сказано в задании."""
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

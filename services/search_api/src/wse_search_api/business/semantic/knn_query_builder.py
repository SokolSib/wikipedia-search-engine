"""Строит kNN-тело ``_search`` из задания (ДЗ «Vector Search», шаг 2): чистая функция, покрыта unit-тестами::

    {"knn": {"field": "embedding", "query_vector": [...], "k": 10, "num_candidates": 100}}

``size`` = ``k`` (``knn`` верхнего уровня возвращает ``k`` хитов; иначе ``size`` по умолчанию был бы 10). Хиты
приходят отсортированными по ``_score``, который для ``cosine`` равен ``(1 + cos) / 2`` (документация Elasticsearch
по dense_vector). У равных score здесь нет определённого порядка (``sort`` заменил бы kNN-ранжирование): сервисы
пересортировывают ``k`` хитов (``ranked_hits``).
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from wse_search_api.business.search.query_builder import SOURCE_FIELDS
from wse_search_api.domain.query import KnnParams

EMBEDDING_FIELD = "embedding"  # как TITLE_FIELD в BM25-билдере: business знает поля индекса по имени (unit-тест)


def build_knn_body(vector: Sequence[float], *, k: int, params: KnnParams, timeout_ms: int) -> dict[str, Any]:
    knn: dict[str, Any] = {
        "field": EMBEDDING_FIELD,
        "query_vector": list(vector),
        "k": k,
        "num_candidates": params.candidates_for(k),
    }
    if params.similarity is not None:
        knn["similarity"] = params.similarity
    return {"knn": knn, "size": k, "_source": list(SOURCE_FIELDS), "timeout": f"{timeout_ms}ms"}

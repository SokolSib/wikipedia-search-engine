"""Builds the kNN ``_search`` body of the assignment (HW «Vector Search», step 2): a pure function, unit-tested::

    {"knn": {"field": "embedding", "query_vector": [...], "k": 10, "num_candidates": 100}}

``size`` = ``k`` (the top-level ``knn`` returns ``k`` hits; ``size`` would otherwise default to 10). Hits come sorted by
``_score``, which for ``cosine`` is ``(1 + cos) / 2`` (Elasticsearch dense_vector docs). Equal scores have no defined
order here (a ``sort`` would replace the kNN ranking): the services re-sort the ``k`` hits (``ranked_hits``).
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from wse_search_api.business.search.query_builder import SOURCE_FIELDS
from wse_search_api.domain.query import KnnParams

EMBEDDING_FIELD = "embedding"  # as TITLE_FIELD in the BM25 builder: business knows the index fields by name (unit test)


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

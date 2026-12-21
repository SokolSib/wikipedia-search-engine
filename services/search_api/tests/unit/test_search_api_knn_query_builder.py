"""kNN body of the assignment (HW «Vector Search», step 2) and the num_candidates rule (D-go5-3 A)."""

from __future__ import annotations

import pytest
from wse_contracts.index_schema import FIELDS
from wse_search_api.business.semantic import knn_query_builder
from wse_search_api.business.semantic.knn_query_builder import build_knn_body
from wse_search_api.domain.query import KnnParams


def test_body_is_the_assignment_knn_with_size_k() -> None:
    body = build_knn_body([0.5, -0.25], k=10, params=KnnParams(), timeout_ms=500)

    assert body == {
        "knn": {"field": "embedding", "query_vector": [0.5, -0.25], "k": 10, "num_candidates": 100},
        "size": 10,
        "_source": ["title", "url"],
        "timeout": "500ms",
    }


@pytest.mark.parametrize(
    ("k", "params", "expected"),
    [
        (10, KnnParams(), 100),  # the assignment example
        (1, KnnParams(), 100),  # min_num_candidates
        (50, KnnParams(), 500),  # k x factor
        (50, KnnParams(num_candidates_factor=100, min_num_candidates=100), 5000),
        (100, KnnParams(num_candidates_factor=100), 10_000),  # Elasticsearch upper bound
        (10, KnnParams(num_candidates=15), 15),  # debug override wins over the formula
    ],
)
def test_num_candidates(k: int, params: KnnParams, expected: int) -> None:
    assert build_knn_body([0.0], k=k, params=params, timeout_ms=500)["knn"]["num_candidates"] == expected


def test_similarity_is_sent_only_when_set() -> None:
    assert "similarity" not in build_knn_body([0.0], k=1, params=KnnParams(), timeout_ms=1)["knn"]
    body = build_knn_body([0.0], k=1, params=KnnParams(similarity=0.3), timeout_ms=1)
    assert body["knn"]["similarity"] == 0.3


def test_the_vector_field_is_the_one_of_the_index_schema() -> None:
    assert knn_query_builder.EMBEDDING_FIELD in FIELDS

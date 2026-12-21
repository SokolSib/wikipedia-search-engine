"""Metrics of the golden set; the first case is the example of the course lesson."""

from __future__ import annotations

import math
from pathlib import Path

import pytest
from wse_eval.golden import load_golden, slug
from wse_eval.metrics import (
    QueryMetrics,
    evaluate,
    mean,
    ndcg_at_k,
    percentile,
    precision_at_k,
    recall_at_k,
    reciprocal_rank,
)

LESSON_RANKED = ["C9", "C2", "C4", "C7", "C1"]
LESSON_RELEVANT = {"C2": 1, "C7": 1}
GOLDEN = Path(__file__).parents[2] / "queries.yaml"


def test_lesson_example() -> None:
    assert recall_at_k(LESSON_RANKED, LESSON_RELEVANT, 5) == 1.0
    assert precision_at_k(LESSON_RANKED, LESSON_RELEVANT, 5) == 0.4
    assert reciprocal_rank(LESSON_RANKED, LESSON_RELEVANT, 5) == 0.5


def test_cut_at_k() -> None:
    assert recall_at_k(LESSON_RANKED, LESSON_RELEVANT, 2) == 0.5
    assert reciprocal_rank(LESSON_RANKED, LESSON_RELEVANT, 1) == 0.0
    assert precision_at_k(LESSON_RANKED[:2], LESSON_RELEVANT, 10) == 0.1  # short list: still divided by K


def test_ndcg_with_grades() -> None:
    judgments = {"A": 2, "B": 1}
    assert ndcg_at_k(["A", "B", "X"], judgments, 3) == 1.0
    swapped = (1 / math.log2(2) + 3 / math.log2(3)) / (3 / math.log2(2) + 1 / math.log2(3))
    assert ndcg_at_k(["B", "A"], judgments, 3) == pytest.approx(swapped)
    assert ndcg_at_k(["X", "Y"], judgments, 2) == 0.0


def test_a_query_without_relevant_documents_is_an_error() -> None:
    with pytest.raises(ValueError, match="relevant"):
        recall_at_k(["A"], {"A": 0}, 1)
    with pytest.raises(ValueError, match="k must"):
        precision_at_k(["A"], {"A": 1}, 0)


def test_mean_and_evaluate() -> None:
    perfect = evaluate(["A"], {"A": 2}, 1)
    assert perfect == QueryMetrics(1.0, 1.0, 1.0, 1.0)
    assert mean([perfect, QueryMetrics(0, 0, 0, 0)]) == QueryMetrics(0.5, 0.5, 0.5, 0.5)


def test_percentile_nearest_rank() -> None:
    samples = [float(v) for v in range(1, 101)]
    assert percentile(samples, 50) == 50.0
    assert percentile(samples, 99) == 99.0
    assert percentile([5.0], 99) == 5.0


def test_slug() -> None:
    assert slug("https://en.wikipedia.org/wiki/Elastic_(company)") == "Elastic_(company)"
    assert slug("https://en.wikipedia.org/wiki/Ra%C3%BAl_Rojas") == "Raúl_Rojas"
    with pytest.raises(ValueError, match="not a Wikipedia"):
        slug("https://example.org/x")


def test_golden_set_is_valid() -> None:
    queries = load_golden(GOLDEN)
    assert len(queries) >= 20
    # eval/README.md: every query has at least one article graded >= 1. A 2 needs an article about the subject: the
    # corpus has none for q02 "distributed systems" (assignment example, v2 regrading, D-go5-8 A).
    assert all(any(grade >= 1 for grade in q.judgments.values()) for q in queries)
    without_subject = {q.id for q in queries if 2 not in q.judgments.values()}
    assert without_subject == {"q02"}

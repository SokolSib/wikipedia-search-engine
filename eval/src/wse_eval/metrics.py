"""Метрики ранжирования одного запроса (чистые функции). Документы — это id (здесь: slug статьи из URL).

``judgments`` сопоставляет документу оценку: 2 — о предмете запроса, 1 — частично релевантен, 0 / нет оценки —
нерелевантен (``eval/README.md``). Для MRR / Recall / Precision документ считается релевантным при оценке >= 1;
nDCG использует оценки с экспоненциальным gain ``2^grade - 1``.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class QueryMetrics:
    ndcg: float
    mrr: float
    recall: float
    precision: float


def precision_at_k(ranked: Sequence[str], judgments: Mapping[str, int], k: int) -> float:
    _check_k(k)
    return sum(1 for doc in ranked[:k] if judgments.get(doc, 0) > 0) / k


def recall_at_k(ranked: Sequence[str], judgments: Mapping[str, int], k: int) -> float:
    _check_k(k)
    relevant = {doc for doc, grade in judgments.items() if grade > 0}
    if not relevant:
        raise ValueError("a query needs at least one relevant document")
    return len(relevant.intersection(ranked[:k])) / len(relevant)


def reciprocal_rank(ranked: Sequence[str], judgments: Mapping[str, int], k: int) -> float:
    _check_k(k)
    return next((1 / rank for rank, doc in enumerate(ranked[:k], start=1) if judgments.get(doc, 0) > 0), 0.0)


def ndcg_at_k(ranked: Sequence[str], judgments: Mapping[str, int], k: int) -> float:
    _check_k(k)
    ideal = _dcg(sorted((grade for grade in judgments.values() if grade > 0), reverse=True)[:k])
    if ideal == 0:
        raise ValueError("a query needs at least one relevant document")
    return _dcg([judgments.get(doc, 0) for doc in ranked[:k]]) / ideal


def evaluate(ranked: Sequence[str], judgments: Mapping[str, int], k: int) -> QueryMetrics:
    return QueryMetrics(
        ndcg=ndcg_at_k(ranked, judgments, k),
        mrr=reciprocal_rank(ranked, judgments, k),
        recall=recall_at_k(ranked, judgments, k),
        precision=precision_at_k(ranked, judgments, k),
    )


def mean(values: Sequence[QueryMetrics]) -> QueryMetrics:
    if not values:
        raise ValueError("no queries")
    count = len(values)
    return QueryMetrics(
        ndcg=sum(v.ndcg for v in values) / count,
        mrr=sum(v.mrr for v in values) / count,
        recall=sum(v.recall for v in values) / count,
        precision=sum(v.precision for v in values) / count,
    )


def percentile(samples: Sequence[float], p: float) -> float:
    """Перцентиль методом nearest-rank (P99 из 125 замеров = 124-й по возрастанию)."""
    if not samples:
        raise ValueError("no samples")
    if not 0 < p <= 100:  # noqa: PLR2004 - диапазон процентов
        raise ValueError("p must be in (0, 100]")
    ordered = sorted(samples)
    return ordered[max(0, math.ceil(p / 100 * len(ordered)) - 1)]


def _dcg(grades: Sequence[int]) -> float:
    return sum((2**grade - 1) / math.log2(rank + 1) for rank, grade in enumerate(grades, start=1))


def _check_k(k: int) -> None:
    if k < 1:
        raise ValueError("k must be >= 1")

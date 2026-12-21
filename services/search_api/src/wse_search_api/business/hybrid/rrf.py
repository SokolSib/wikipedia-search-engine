"""Reciprocal rank fusion (lesson 6): ``score(d) = Σ weight_i / (rank_constant + rank_i(d))``, ranks from 1.

Raw BM25 and cosine scores live on different scales and must not be added (lesson 6): RRF uses only positions. A
document found by one list gets the contribution of that list only. Ties go to the better best rank, then to the url,
so the order is stable between runs (eval checks it). Elasticsearch has RRF built in, but behind a paid license (403
on basic, checked in go 5), so it is computed here (D-go5-6 B).
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from wse_search_api.domain.result import SearchHit


@dataclass(frozen=True, slots=True)
class Ranking:
    hits: Sequence[SearchHit]  # best first
    weight: float


def fuse(rankings: Sequence[Ranking], *, rank_constant: int, limit: int) -> tuple[SearchHit, ...]:
    scores: dict[str, float] = {}
    best_rank: dict[str, int] = {}
    first_seen: dict[str, SearchHit] = {}
    for ranking in rankings:
        if ranking.weight == 0:  # a branch turned off must not touch the order, not even the tie-break
            continue
        for rank, hit in enumerate(ranking.hits, start=1):
            key = hit.url  # pages.url is UNIQUE: one document, one url
            scores[key] = scores.get(key, 0.0) + ranking.weight / (rank_constant + rank)
            best_rank[key] = min(best_rank.get(key, rank), rank)
            first_seen.setdefault(key, hit)
    order = sorted(scores, key=lambda key: (-scores[key], best_rank[key], key))
    return tuple(SearchHit(title=first_seen[key].title, url=key, score=scores[key]) for key in order[:limit])

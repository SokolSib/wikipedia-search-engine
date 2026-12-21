"""Reciprocal rank fusion (урок 6): ``score(d) = Σ weight_i / (rank_constant + rank_i(d))``, ранги с 1.

Сырые score BM25 и косинуса живут в разных шкалах, складывать их нельзя (урок 6): RRF использует только позиции.
Документ, найденный одним списком, получает вклад только этого списка. При равенстве выигрывает лучший ранг, затем
url, так что порядок стабилен между прогонами (eval это проверяет). В Elasticsearch RRF встроен, но за платной
лицензией (403 на basic, проверено в go 5), поэтому он считается здесь (D-go5-6 B).
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from wse_search_api.domain.result import SearchHit


@dataclass(frozen=True, slots=True)
class Ranking:
    hits: Sequence[SearchHit]  # лучшие первыми
    weight: float


def fuse(rankings: Sequence[Ranking], *, rank_constant: int, limit: int) -> tuple[SearchHit, ...]:
    scores: dict[str, float] = {}
    best_rank: dict[str, int] = {}
    first_seen: dict[str, SearchHit] = {}
    for ranking in rankings:
        if ranking.weight == 0:  # выключенная ветка не должна влиять на порядок, даже на разрешение равенств
            continue
        for rank, hit in enumerate(ranking.hits, start=1):
            key = hit.url  # pages.url — UNIQUE: один документ, один url
            scores[key] = scores.get(key, 0.0) + ranking.weight / (rank_constant + rank)
            best_rank[key] = min(best_rank.get(key, rank), rank)
            first_seen.setdefault(key, hit)
    order = sorted(scores, key=lambda key: (-scores[key], best_rank[key], key))
    return tuple(SearchHit(title=first_seen[key].title, url=key, score=scores[key]) for key in order[:limit])

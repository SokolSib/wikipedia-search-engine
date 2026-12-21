"""Поисковый запрос после валидации: текст, страница и параметры BM25 (``config/search-api.yaml``, секция bm25)."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

# Границы параметров BM25: общие для конфига (host/settings.py) и отладочных overrides (api).
MAX_BOOST = 20.0
MAX_FUZZINESS_TERMS = 32
MINIMUM_SHOULD_MATCH_PATTERN = r"^(|-?[0-9]{1,3}%?)$"  # "" = выкл.; "2", "-1", "75%"
FUZZINESS_PATTERN = r"^(|AUTO|[0-2])$"  # "" = выкл.


class MultiMatchType(StrEnum):
    BEST_FIELDS = "best_fields"  # умолчание Elasticsearch = задание
    MOST_FIELDS = "most_fields"
    CROSS_FIELDS = "cross_fields"


class Operator(StrEnum):
    OR = "or"  # умолчание Elasticsearch = задание
    AND = "and"


@dataclass(frozen=True, slots=True)
class Bm25Params:
    """Умолчания — запрос из задания: ``multi_match`` по ``title^3, body^1`` (решение владельца D-go3-4 A).

    Пустые ``minimum_should_match`` / ``fuzziness`` и нулевой ``phrase_boost`` означают "не отправляется в
    Elasticsearch".
    """

    title_boost: float = 3.0
    body_boost: float = 1.0
    type: MultiMatchType = MultiMatchType.BEST_FIELDS
    tie_breaker: float = 0.0
    operator: Operator = Operator.OR
    minimum_should_match: str = ""
    fuzziness: str = ""
    fuzziness_max_terms: int = 2  # урок 4: fuzziness дорогой, только для коротких запросов
    phrase_boost: float = 0.0


@dataclass(frozen=True, slots=True)
class SearchQuery:
    text: str  # нормализован, непустой
    offset: int
    size: int
    params: Bm25Params
    explain: bool = False


# Elasticsearch: num_candidates <= 10 000 и >= k.
MAX_NUM_CANDIDATES = 10_000


@dataclass(frozen=True, slots=True)
class KnnParams:
    """Параметры kNN (``config/search-api.yaml``, секция knn; D-go5-3 A, D-go5-7 A).

    ``num_candidates = min(10 000, max(min_num_candidates, k * num_candidates_factor))`` — пример из задания (k 10
    -> 100). ``num_candidates`` > 0 заменяет формулу (отладка, eval). ``similarity`` — минимальный сырой косинус
    (-1..1, ``knn.similarity`` Elasticsearch), None = выкл.
    """

    num_candidates_factor: int = 10
    min_num_candidates: int = 100
    num_candidates: int = 0
    similarity: float | None = None

    def candidates_for(self, k: int) -> int:
        if self.num_candidates:
            return self.num_candidates
        return min(MAX_NUM_CANDIDATES, max(self.min_num_candidates, k * self.num_candidates_factor))


@dataclass(frozen=True, slots=True)
class HybridParams:
    """Reciprocal rank fusion в search-api (D-go5-6 B; RRF в Elasticsearch требует платной лицензии):
    ``score = Σ weight_i / (rank_constant + rank_i)`` по топ-``window`` BM25 и kNN, ранги с 1."""

    rank_constant: int = 60
    window: int = 50
    bm25_weight: float = 1.0
    knn_weight: float = 1.0


@dataclass(frozen=True, slots=True)
class SemanticQuery:
    text: str  # нормализован, непустой
    k: int
    params: KnnParams

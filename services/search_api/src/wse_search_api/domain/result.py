"""Что возвращает поиск: ранжированные хиты (title, url, сырой score BM25 — не нормализован в 0..1) и страница."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True, slots=True)
class SearchHit:
    title: str
    url: str
    score: float
    explanation: dict[str, Any] | None = None  # только с explain (отладка)


@dataclass(frozen=True, slots=True)
class SearchPage:
    """Один ответ поискового индекса."""

    hits: tuple[SearchHit, ...]
    total: int
    took_ms: int


@dataclass(frozen=True, slots=True)
class SearchResult:
    hits: tuple[SearchHit, ...]
    total: int
    offset: int
    size: int


@dataclass(frozen=True, slots=True)
class Readiness:
    """``checks``: имя -> "ok" или причина, по которой не готово."""

    checks: dict[str, str]

    @property
    def ready(self) -> bool:
        return all(value == "ok" for value in self.checks.values())


@dataclass(frozen=True, slots=True)
class RankedResult:
    """Ответ ``/semantic`` и ``/hybrid``: топ-``k`` хитов по score, без пагинации."""

    hits: tuple[SearchHit, ...]
    k: int

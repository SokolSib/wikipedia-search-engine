"""Подсказки поисковой строки (``GET /suggest``, go 6): статьи, чей заголовок начинается как запрос, и исправление
опечаток.

Подсказки — удобство веб-UI, а не задание курса: они читают только ``title`` и ``body`` индекса (ограничение курса 3)
и никогда не вызывают embedding-service (вектор на каждое нажатие слишком дорог, D-go6-15 A).
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum


class CorrectionField(StrEnum):
    TITLE = "title"
    BODY = "body"  # словарь богаче: слова статей, а не только их заголовков


@dataclass(frozen=True, slots=True)
class SuggestParams:
    correction_field: CorrectionField = CorrectionField.BODY
    max_edits: int = 2  # term suggester Elasticsearch: 1 или 2


@dataclass(frozen=True, slots=True)
class SuggestedArticle:
    title: str
    url: str


@dataclass(frozen=True, slots=True)
class TermCorrection:
    """Слово запроса (``offset``/``length`` в тексте, отправленном в Elasticsearch) и его лучшая замена."""

    offset: int
    length: int
    text: str


@dataclass(frozen=True, slots=True)
class SuggestPage:
    """Один ответ поискового индекса на запрос подсказок."""

    articles: tuple[SuggestedArticle, ...]
    corrections: tuple[TermCorrection, ...]
    took_ms: int


@dataclass(frozen=True, slots=True)
class Suggestions:
    articles: tuple[SuggestedArticle, ...]
    did_you_mean: str | None

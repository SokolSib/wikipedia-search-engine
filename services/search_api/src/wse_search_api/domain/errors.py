"""Ошибки поиска. ``api`` отображает каждую в HTTP-статус и стабильный ``error.code`` (analysis D-go3-6)."""

from __future__ import annotations


class SearchError(Exception):
    """Базовый класс: на запрос невозможно ответить."""


class InvalidQueryError(SearchError):
    """Запрос пуст после нормализации, слишком длинный, в нём слишком много термов или выключенные отладочные
    параметры (422)."""


class ResultWindowExceededError(SearchError):
    """``from + size`` выходит за окно результатов, разрешённое Elasticsearch (400)."""


class SearchUnavailableError(SearchError):
    """Elasticsearch недоступен (503)."""


class IndexUnavailableError(SearchError):
    """Alias ещё не существует (индексатор не запускался) (503)."""


class SearchTimeoutError(SearchError):
    """Elasticsearch не ответил в пределах бюджета времени или ответил с ``timed_out`` (504)."""


class SearchBackendError(SearchError):
    """Elasticsearch ответил ошибкой (502)."""


class EmbeddingUnavailableError(SearchError):
    """embedding-service недоступен или перегружен: вектора для запроса нет (503)."""


class EmbeddingTimeoutError(SearchError):
    """embedding-service не ответил за ``embedding.timeout_ms`` (504)."""


class EmbeddingBackendError(SearchError):
    """embedding-service отклонил запрос или вернул вектор неверной размерности (502)."""

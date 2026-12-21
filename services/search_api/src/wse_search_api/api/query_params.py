"""Неизвестные query-параметры — это 422, а не молчаливый пропуск (глубокое саморевью go 5).

FastAPI отбрасывает параметры, которые маршрут не объявляет. Для поискового API это прячет ошибки: ``/semantic``
с BM25-параметром или ``rank_constnt=10`` отвечал 200 с умолчаниями, и eval сообщал о конфигурации, которая
не запускалась.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable

from fastapi import Request

from wse_search_api.domain.errors import InvalidQueryError


def only_query_params(*groups: Iterable[str]) -> Callable[[Request], None]:
    """Зависимость маршрута: каждый query-параметр запроса должен входить в одну из ``groups``."""
    known = frozenset(name for group in groups for name in group)

    def check(request: Request) -> None:
        if unknown := sorted(set(request.query_params) - known):
            raise InvalidQueryError(f"unknown parameters: {', '.join(unknown)}")

    return check

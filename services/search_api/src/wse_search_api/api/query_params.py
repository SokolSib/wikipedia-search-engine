"""Unknown query parameters are a 422, not silently ignored (deep self-review of go 5).

FastAPI drops parameters a route does not declare. For a search API that hides mistakes: ``/semantic`` given a BM25
knob, or ``rank_constnt=10``, answered 200 with the defaults, and eval reported a configuration that never ran.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable

from fastapi import Request

from wse_search_api.domain.errors import InvalidQueryError


def only_query_params(*groups: Iterable[str]) -> Callable[[Request], None]:
    """A route dependency: every query parameter of the request must be one of ``groups``."""
    known = frozenset(name for group in groups for name in group)

    def check(request: Request) -> None:
        if unknown := sorted(set(request.query_params) - known):
            raise InvalidQueryError(f"unknown parameters: {', '.join(unknown)}")

    return check

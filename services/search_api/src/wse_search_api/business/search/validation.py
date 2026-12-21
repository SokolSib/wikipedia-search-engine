"""Checks shared by ``/search``, ``/semantic`` and ``/hybrid``: the query text and the debug overrides.

A request beyond the limits of ``config/search-api.yaml`` is rejected here, before Elasticsearch and embedding-service,
with an error ``api`` turns into 422 (analysis D-go3-2).
"""

from __future__ import annotations

import dataclasses
import math
import types
import typing
from typing import Any

from wse_search_api.business.search.normalizer import count_terms, normalize_query
from wse_search_api.domain.errors import InvalidQueryError


def validated_text(text: str, *, max_chars: int, max_terms: int) -> str:
    """The normalized query, or ``InvalidQueryError`` when it is empty, too long or has too many terms."""
    normalized = normalize_query(text)
    if not normalized:
        raise InvalidQueryError("q must contain at least one non-space character")
    if len(normalized) > max_chars:
        raise InvalidQueryError(f"q is longer than {max_chars} characters")
    if (terms := count_terms(normalized)) > max_terms:
        raise InvalidQueryError(f"q has {terms} terms, at most {max_terms} are allowed")
    return normalized


def check_debug_allowed(*, requested: bool, allowed: bool) -> None:
    if requested and not allowed:
        raise InvalidQueryError("debug parameters are disabled (debug.allow_param_overrides: false)")


def with_overrides[P](defaults: P, overrides: dict[str, object]) -> P:
    """``defaults`` (a frozen dataclass of knobs) with the ``overrides`` that name its fields, coerced to their types:
    a plain ``"and"`` must become ``Operator.AND``. Unknown names are the caller's business (see ``split_overrides``).

    The HTTP layer already parses the values; this keeps the services safe for any caller of their protocols. Bounds
    are checked by the callers (API query constraints, settings schema).
    """
    hints = typing.get_type_hints(type(defaults))
    typed: dict[str, Any] = {}
    for name, value in overrides.items():
        if isinstance(value, bool) or not isinstance(value, (str, int, float)):
            raise InvalidQueryError(f"invalid value for {name}: {value!r}")
        try:
            typed[name] = _coerce(hints[name], value)
        except (ValueError, TypeError) as exc:
            raise InvalidQueryError(f"invalid value for {name}: {value!r}") from exc
    return dataclasses.replace(defaults, **typed)  # type: ignore[type-var]


def split_overrides(overrides: dict[str, object], *groups: type) -> list[dict[str, object]]:
    """Splits debug overrides between knob dataclasses by field name; a name of no group is ``InvalidQueryError``."""
    names = [{field.name for field in dataclasses.fields(group)} for group in groups]
    if unknown := sorted(set(overrides) - set().union(*names)):
        raise InvalidQueryError(f"unknown parameters: {', '.join(unknown)}")
    return [{name: value for name, value in overrides.items() if name in group} for group in names]


def _coerce(hint: Any, value: str | float) -> object:
    if isinstance(hint, types.UnionType):  # float | None: the overrides never carry None
        hint = next(arg for arg in typing.get_args(hint) if arg is not types.NoneType)
    if hint is int and isinstance(value, float) and not value.is_integer():
        raise ValueError("not an integer")  # int(15.9) would silently be 15
    coerced = hint(value)
    if isinstance(coerced, float) and not math.isfinite(coerced):
        raise ValueError("not a finite number")  # a NaN weight would make the RRF order arbitrary
    return coerced

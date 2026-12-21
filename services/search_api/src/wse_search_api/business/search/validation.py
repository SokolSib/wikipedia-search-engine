"""Общие проверки ``/search``, ``/semantic`` и ``/hybrid``: текст запроса и отладочные overrides.

Запрос сверх лимитов ``config/search-api.yaml`` отклоняется здесь, до Elasticsearch и embedding-service, ошибкой,
которую ``api`` превращает в 422 (analysis D-go3-2).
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
    """Нормализованный запрос или ``InvalidQueryError``, если он пуст, слишком длинный или термов слишком
    много."""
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
    """``defaults`` (frozen dataclass параметров) с ``overrides``, названными по его полям и приведёнными к их типам:
    простой ``"and"`` должен стать ``Operator.AND``. Неизвестные имена — забота вызывающего (см. ``split_overrides``).

    HTTP-слой уже разбирает значения; это защищает сервисы для любого вызывающего их протоколы. Границы
    проверяют вызывающие (ограничения query-параметров API, схема настроек).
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
    """Раскладывает отладочные overrides по dataclass параметров по имени поля; чужое имя — ``InvalidQueryError``."""
    names = [{field.name for field in dataclasses.fields(group)} for group in groups]
    if unknown := sorted(set(overrides) - set().union(*names)):
        raise InvalidQueryError(f"unknown parameters: {', '.join(unknown)}")
    return [{name: value for name, value in overrides.items() if name in group} for group in names]


def _coerce(hint: Any, value: str | float) -> object:
    if isinstance(hint, types.UnionType):  # float | None: overrides никогда не несут None
        hint = next(arg for arg in typing.get_args(hint) if arg is not types.NoneType)
    if hint is int and isinstance(value, float) and not value.is_integer():
        raise ValueError("not an integer")  # int(15.9) молча дал бы 15
    coerced = hint(value)
    if isinstance(coerced, float) and not math.isfinite(coerced):
        raise ValueError("not a finite number")  # вес NaN сделал бы порядок RRF произвольным
    return coerced

"""Итоговая конфигурация строками ``key | value | source`` с замаскированными секретами (для CLI и лога старта)."""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from enum import Enum
from typing import Any

from pydantic import BaseModel, SecretStr

from wse_settings.loader import LoadedSettings, SettingsModel

MASK = "******"
_SECRET_NAME = re.compile(r"(password|secret|token|api_key|credentials?)$")
_URL_USERINFO = re.compile(r"(?P<scheme>[a-z][a-z0-9+.-]*://)[^/@\s]+@", re.IGNORECASE)


@dataclass(frozen=True, slots=True)
class SnapshotRow:
    key: str
    value: str
    source: str


def snapshot(loaded: LoadedSettings[Any]) -> list[SnapshotRow]:
    rows: list[SnapshotRow] = []
    for key, value in _walk(loaded.settings):
        source = loaded.sources.get(key)
        rows.append(SnapshotRow(key, _display(key, value), str(source) if source else "(default)"))
    return rows


def log_snapshot(logger: logging.Logger, loaded: LoadedSettings[Any]) -> None:
    """Одна структурная запись с замаскированной итоговой конфигурацией (RULES §7.1)."""
    logger.info(
        "effective configuration",
        extra={
            "service": loaded.service,
            "config": {row.key: f"{row.value} [{row.source}]" for row in snapshot(loaded)},
        },
    )


def format_table(rows: list[SnapshotRow]) -> str:
    if not rows:
        return ""
    width_key = max(len(r.key) for r in rows)
    width_value = max(len(r.value) for r in rows)
    return "\n".join(f"{r.key:<{width_key}}  {r.value:<{width_value}}  [{r.source}]" for r in rows)


def _walk(model: BaseModel, prefix: str = "") -> list[tuple[str, Any]]:
    items: list[tuple[str, Any]] = []
    for name in type(model).model_fields:
        value = getattr(model, name)
        key = f"{prefix}{name}"
        if isinstance(value, SettingsModel):
            items.extend(_walk(value, f"{key}."))
        else:
            items.append((key, value))
    return items


def _display(key: str, value: Any) -> str:
    if isinstance(value, SecretStr) or _SECRET_NAME.search(key.rpartition(".")[2]):
        return MASK
    if isinstance(value, Enum):
        return str(value.value)
    return _URL_USERINFO.sub(rf"\g<scheme>{MASK}@", str(value))  # http://user:pass@host -> http://******@host

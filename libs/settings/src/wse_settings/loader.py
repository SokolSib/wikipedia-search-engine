"""Загрузчик конфигурации — "Consul в репозитории" (RULES §7.1).

Порядок разрешения, побеждает последний::

    config/common.yaml  ->  config/<service>.yaml  ->  окружение <SERVICE>__<SECTION>__<KEY>

Каждое итоговое значение помнит, откуда оно пришло, поэтому ``python -m wse_settings show`` может вывести
итоговую конфигурацию вместе с источником каждого ключа. pydantic-settings не умеет сообщать источник
значения (анализ go-0, решение D2), отсюда этот небольшой загрузчик поверх обычных моделей pydantic.
"""

from __future__ import annotations

import json
import os
import re
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, ConfigDict, ValidationError

CONFIG_DIR_ENV = "WSE_CONFIG_DIR"
COMMON_FILE = "common.yaml"
ENV_DELIMITER = "__"

_PLACEHOLDER = re.compile(r"\$\{([A-Z_][A-Z0-9_]*)\}")


class SettingsModel(BaseModel):
    """Базовый класс любой схемы настроек: неизвестные ключи — ошибка, экземпляры неизменяемы."""

    model_config = ConfigDict(extra="forbid", frozen=True)


class ConfigError(Exception):
    """Конфигурацию не удалось загрузить; сообщение называет файл (или переменную) и ключ."""


class SourceKind(StrEnum):
    COMMON = "common"
    SERVICE = "service"
    ENV = "env"


@dataclass(frozen=True, slots=True)
class Source:
    kind: SourceKind
    origin: str  # имя файла (``common.yaml``) или имя переменной окружения

    def __str__(self) -> str:
        return self.origin if self.kind is not SourceKind.ENV else f"env:{self.origin}"


@dataclass(frozen=True, slots=True)
class LoadedSettings[M: SettingsModel]:
    service: str
    settings: M
    sources: Mapping[str, Source]  # ключ через точку -> откуда пришло значение
    config_dir: Path


def env_prefix(service: str) -> str:
    """``search-api`` -> ``SEARCH_API__``."""
    return service.upper().replace("-", "_") + ENV_DELIMITER


def find_config_dir(environ: Mapping[str, str] | None = None, start: Path | None = None) -> Path:
    """``$WSE_CONFIG_DIR`` или ближайший ``config/`` с ``common.yaml`` вверх от ``start`` (cwd)."""
    env = os.environ if environ is None else environ
    if explicit := env.get(CONFIG_DIR_ENV):
        path = Path(explicit)
        if not (path / COMMON_FILE).is_file():
            raise ConfigError(f"{CONFIG_DIR_ENV}={explicit}: {COMMON_FILE} not found there")
        return path
    here = (start or Path.cwd()).resolve()
    for folder in (here, *here.parents):
        candidate = folder / "config"
        if (candidate / COMMON_FILE).is_file():
            return candidate
    raise ConfigError(f"config/{COMMON_FILE} not found above {here}; set {CONFIG_DIR_ENV}")


def load_settings[M: SettingsModel](
    service: str,
    model: type[M],
    *,
    config_dir: Path | None = None,
    environ: Mapping[str, str] | None = None,
) -> LoadedSettings[M]:
    """Разрешить common -> service -> env, подставить ``${VAR}``, провалидировать через ``model``."""
    env = os.environ if environ is None else environ
    folder = config_dir or find_config_dir(env)
    data, sources = merge_files(service, model, folder)
    _apply_env(service, data, sources, env)  # env побеждает: плейсхолдер, переопределённый env, не разрешается
    _substitute_placeholders(data, sources, env)
    try:
        settings = model.model_validate(data)
    except ValidationError as exc:
        raise ConfigError(_describe(service, exc, sources)) from None
    return LoadedSettings(service=service, settings=settings, sources=dict(sources), config_dir=folder)


def merge_files(service: str, model: type[SettingsModel], config_dir: Path) -> tuple[dict[str, Any], dict[str, Source]]:
    """Слить ``common.yaml`` (только секции, объявленные сервисом) и ``<service>.yaml``; без env и подстановок."""
    data: dict[str, Any] = {}
    sources: dict[str, Source] = {}
    common = read_yaml(config_dir / COMMON_FILE)
    declared = set(model.model_fields)
    for section, value in common.items():
        if section in declared:
            _merge(data, sources, {section: value}, Source(SourceKind.COMMON, COMMON_FILE))
    service_file = config_dir / f"{service}.yaml"
    if not service_file.is_file():
        raise ConfigError(f"{service_file.name}: file not found in {config_dir}")
    _merge(data, sources, read_yaml(service_file), Source(SourceKind.SERVICE, service_file.name))
    return data, sources


def read_yaml(path: Path) -> dict[str, Any]:
    try:
        loaded = yaml.safe_load(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise ConfigError(f"{path.name}: file not found in {path.parent}") from None
    except yaml.YAMLError as exc:
        raise ConfigError(f"{path.name}: invalid YAML: {exc}") from None
    if loaded is None:
        return {}
    if not isinstance(loaded, dict):
        raise ConfigError(f"{path.name}: top level must be a mapping of sections")
    return loaded


def missing_keys(model: type[BaseModel], data: Mapping[str, Any], prefix: str = "") -> list[str]:
    """Листовые поля ``model``, не прописанные явно в ``data`` (правило "каждый ключ виден")."""
    missing: list[str] = []
    for name, field in model.model_fields.items():
        key = f"{prefix}{name}"
        annotation = field.annotation
        if isinstance(annotation, type) and issubclass(annotation, BaseModel):
            nested = data.get(name)
            if isinstance(nested, Mapping):
                missing.extend(missing_keys(annotation, nested, f"{key}."))
            else:
                missing.extend(f"{key}.{leaf}" for leaf in leaf_keys(annotation))
        elif name not in data:
            missing.append(key)
    return missing


def leaf_keys(model: type[BaseModel], prefix: str = "") -> list[str]:
    keys: list[str] = []
    for name, field in model.model_fields.items():
        annotation = field.annotation
        if isinstance(annotation, type) and issubclass(annotation, BaseModel):
            keys.extend(leaf_keys(annotation, f"{prefix}{name}."))
        else:
            keys.append(f"{prefix}{name}")
    return keys


# ---------------------------------------------------------------- внутреннее


def _merge(data: dict[str, Any], sources: dict[str, Source], incoming: Mapping[str, Any], source: Source) -> None:
    for key, value in _flatten(incoming):
        if isinstance(value, Mapping):  # пустая секция молча затёрла бы унаследованную
            raise ConfigError(f"{source}: {key}: empty section; remove it or set its keys")
        _set(data, key, value, source)
        sources[key] = source


def _flatten(tree: Mapping[str, Any], prefix: str = "") -> Iterator[tuple[str, Any]]:
    for name, value in tree.items():
        key = f"{prefix}{name}"
        if isinstance(value, Mapping) and value:
            yield from _flatten(value, f"{key}.")
        else:
            yield key, value


def _set(data: dict[str, Any], dotted: str, value: Any, source: Source) -> None:
    parts = dotted.split(".")
    node = data
    for part in parts[:-1]:
        child = node.setdefault(part, {})
        if not isinstance(child, dict):
            raise ConfigError(f"{source}: {dotted}: '{part}' is a value, not a section")
        node = child
    if isinstance(node.get(parts[-1]), dict) and not isinstance(value, dict):
        raise ConfigError(f"{source}: {dotted}: is a section, cannot be replaced by a value")
    node[parts[-1]] = value


def _substitute_placeholders(data: dict[str, Any], sources: Mapping[str, Source], env: Mapping[str, str]) -> None:
    for key, value in list(_flatten(data)):
        if not isinstance(value, str) or "${" not in value or sources[key].kind is SourceKind.ENV:
            continue

        def resolve(match: re.Match[str], key: str = key) -> str:
            name = match.group(1)
            if name not in env:
                raise ConfigError(f"{sources[key]}: {key}: environment variable {name} is not set")
            return env[name]

        if "${" in _PLACEHOLDER.sub("", value):
            raise ConfigError(f"{sources[key]}: {key}: malformed placeholder, expected ${{UPPER_SNAKE_NAME}}")
        _set(data, key, _PLACEHOLDER.sub(resolve, value), sources[key])


def _apply_env(service: str, data: dict[str, Any], sources: dict[str, Source], env: Mapping[str, str]) -> None:
    prefix = env_prefix(service)
    for name in sorted(env):
        if not name.startswith(prefix):
            continue
        parts = name[len(prefix) :].lower().split(ENV_DELIMITER)
        if not all(parts):
            raise ConfigError(f"env:{name}: expected {prefix}<SECTION>__<KEY>")
        key = ".".join(parts)
        source = Source(SourceKind.ENV, name)
        _set(data, key, _env_value(env[name], current=_get(data, parts)), source)
        sources[key] = source


def _get(data: dict[str, Any], parts: list[str]) -> Any:
    """Значение ключа из файлов или None, если в файлах его нет."""
    node: Any = data
    for part in parts:
        if not isinstance(node, dict) or part not in node:
            return None
        node = node[part]
    return node


def _env_value(raw: str, *, current: Any) -> Any:
    """Переменная окружения всегда строка; ключам-спискам и ключам-словарям (``excluded_namespaces``) нужна структура.

    JSON разбирается, только если в файлах для этого ключа список или словарь
    (``CRAWLER__CRAWL__EXCLUDED_NAMESPACES='["Special","File"]'``): скалярный ключ, а тем более секрет, никогда
    не переинтерпретируется, каким бы ни был его первый символ. Всё остальное остаётся сырой строкой, и pydantic
    приводит скаляры (``"5"`` -> 5). Невалидный JSON остаётся строкой, так что ошибка назовёт переменную и ключ.
    Само значение никогда не логируется: это может быть секрет.
    """
    if isinstance(current, (list, dict)):
        try:
            return json.loads(raw)
        except json.JSONDecodeError:
            pass
    return raw


def _describe(service: str, exc: ValidationError, sources: Mapping[str, Source]) -> str:
    lines = [f"invalid configuration for service '{service}':"]
    for error in exc.errors():
        key = ".".join(str(part) for part in error["loc"])
        lines.append(f"  {_source_of(key, sources)}: {key}: {error['msg']}")
    return "\n".join(lines)


def _source_of(key: str, sources: Mapping[str, Source]) -> str:
    probe = key
    while probe:
        if probe in sources:
            return str(sources[probe])
        probe = probe.rpartition(".")[0]
    matches = sorted({str(src) for k, src in sources.items() if k.startswith(f"{key}.")})
    return ", ".join(matches) if matches else "(not set)"

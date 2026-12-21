"""Общая настройка pytest для всего workspace.

- Маркер уровня (unit / integration / e2e) берётся из папки: ``*/tests/unit/...`` -> ``unit``.
  Контрактные тесты уровня репозитория в ``tests/`` — ``unit`` (без инфраструктуры). Тест вне этих папок —
  ошибка сбора, поэтому ``pytest -m unit`` и ``pytest -m integration`` никогда ничего молча не пропускают.
- На Windows async-тесты идут на ``SelectorEventLoop``: psycopg не поддерживает ``ProactorEventLoop``.
- Интеграционные тесты получают одноразовую базу ``wse_test_<hex>``, которая потом удаляется (решение go-0 D7).
  Подключение: ``config/common.yaml`` + ``config/tests.yaml`` + env ``TESTS__POSTGRES__*``, пароль ``PG_PASSWORD``.
"""

from __future__ import annotations

import asyncio
import time
import uuid
from collections.abc import Callable, Iterator, Mapping
from pathlib import Path

import psycopg
import pytest
from psycopg import sql
from wse_common.aio import loop_factory
from wse_common.db import make_conninfo
from wse_settings import SettingsModel, load_settings
from wse_settings.sections import ElasticsearchSettings, PostgresSettings

REPO_ROOT = Path(__file__).parent
CONFIG_DIR = REPO_ROOT / "config"
LEVELS = ("unit", "integration", "e2e")


class HarnessSettings(SettingsModel):
    """Схема настроек самой тестовой обвязки (``config/tests.yaml``)."""

    postgres: PostgresSettings
    elasticsearch: ElasticsearchSettings


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    for item in items:
        parts = item.path.resolve().relative_to(REPO_ROOT).parts
        levels = [level for level in LEVELS if level in parts[:-1]]
        if not levels and parts[0] == "tests":
            levels = ["unit"]
        if len(levels) != 1:
            raise pytest.UsageError(f"{item.nodeid}: place the test under a unit/, integration/ or e2e/ folder")
        item.add_marker(getattr(pytest.mark, levels[0]))


def pytest_asyncio_loop_factories(
    config: pytest.Config, item: pytest.Item
) -> Mapping[str, Callable[[], asyncio.AbstractEventLoop]]:
    # Должен быть непустой mapping (None pytest-asyncio 1.5 отвергает); одна фабрика сохраняет test id неизменными.
    return {"default": loop_factory() or asyncio.new_event_loop}


@pytest.fixture(scope="session")
def harness_schema() -> type[HarnessSettings]:
    return HarnessSettings


@pytest.fixture(scope="session")
def harness_settings() -> HarnessSettings:
    return load_settings("tests", HarnessSettings, config_dir=CONFIG_DIR).settings


@pytest.fixture
def pg_database(harness_settings: HarnessSettings) -> Iterator[PostgresSettings]:
    """Свежая пустая база на один тест; отдаёт (yield) настройки, указывающие на неё."""
    admin = harness_settings.postgres
    name = f"wse_test_{uuid.uuid4().hex[:12]}"
    conninfo = make_conninfo(admin, application_name="wse-tests")
    with psycopg.connect(conninfo, autocommit=True) as conn:
        conn.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
    try:
        yield admin.model_copy(update={"database": name})
    finally:
        _drop_database(conninfo, name)


def _drop_database(conninfo: str, name: str, attempts: int = 25) -> None:
    """``WITH (FORCE)`` закрывает наши собственные оставшиеся сессии; серверный процесс (autovacuum), который только
    что вошёл в базу, не-суперпользователь завершить не может — он уходит через мгновение, поэтому коротко ретраим."""
    statement = sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(name))
    for attempt in range(attempts):
        try:
            with psycopg.connect(conninfo, autocommit=True) as conn:
                conn.execute(statement)
            return
        except psycopg.errors.InsufficientPrivilege, psycopg.errors.ObjectInUse:
            if attempt == attempts - 1:
                raise
            time.sleep(0.2)

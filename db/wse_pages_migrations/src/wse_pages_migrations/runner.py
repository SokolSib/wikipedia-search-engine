"""Раннер миграций: порядок, таблица версий, advisory lock, одна транзакция на миграцию, контрольные суммы.

Блокировка и миграции используют одно выделенное соединение (не пул): session-level advisory lock живёт, пока
жива сессия, а пул сбросил бы или пересоздал соединение под ним (анализ go-0, Context7 psycopg).
"""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Any

import psycopg
from psycopg import AsyncConnection
from psycopg.rows import DictRow, dict_row
from wse_common.db import SqlScriptReader

from wse_pages_migrations.migration import Migration, MigrationError

#: Постоянный ключ ``pg_advisory_lock``, общий для всех раннеров этой БД ("wse" + 1).
LOCK_KEY = 0x0077_7365_0001
LOCK_POLL_S = 0.5

_sql = SqlScriptReader("wse_pages_migrations", folder="sql")
_log = logging.getLogger(__name__)


class State(StrEnum):
    APPLIED = "applied"
    PENDING = "pending"
    CHANGED = "changed"  # применена, но скрипт отличается от записанной контрольной суммы
    MISSING = "missing"  # записана в version_info, в коде отсутствует
    OUT_OF_ORDER = "out-of-order"  # не применена, но более новая версия уже применена (решение D14: не применяется)


#: Состояния, при которых ``up`` отказывается запускаться, а ``verify`` падает.
BLOCKING = frozenset({State.CHANGED, State.MISSING, State.OUT_OF_ORDER})


@dataclass(frozen=True, slots=True)
class MigrationStatus:
    version: int
    name: str
    state: State
    applied_at: datetime | None = None


class MigrationRunner:
    def __init__(self, conninfo: str, migrations: Sequence[Migration], *, lock_timeout_s: float) -> None:
        self._conninfo = conninfo
        self._migrations = sorted(migrations, key=lambda m: m.version())
        self._lock_timeout_s = lock_timeout_s

    async def up(self) -> list[Migration]:
        """Применить все ожидающие миграции в порядке версий. Отказ, если применённая миграция была изменена."""
        async with await self._connect() as conn:
            await self._acquire_lock(conn)
            try:
                await self._execute(conn, "create_version_info.sql")
                statuses = await self._statuses(conn, table_exists=True)
                broken = [s for s in statuses if s.state in BLOCKING]
                if broken:
                    raise MigrationError(_describe(broken))
                pending = {s.version for s in statuses if s.state is State.PENDING}
                applied_now: list[Migration] = []
                for migration in (m for m in self._migrations if m.version() in pending):
                    started = time.perf_counter()
                    try:
                        await self._apply(conn, migration)
                    except psycopg.Error as exc:
                        raise MigrationError(f"{migration.name()} failed and was rolled back: {exc}") from exc
                    applied_now.append(migration)
                    _log.info(
                        "migration applied",
                        extra={
                            "migration": migration.name(),
                            "elapsed_ms": round((time.perf_counter() - started) * 1000),
                        },
                    )
                _log.info(
                    "migrations up to date", extra={"applied_now": len(applied_now), "total": len(self._migrations)}
                )
                return applied_now
            finally:
                await _release_lock(conn)

    async def status(self) -> list[MigrationStatus]:
        """Состояние каждой известной и записанной миграции; ничего не создаёт."""
        async with await self._connect() as conn:
            row = await (await conn.execute(_sql.read("version_table_exists.sql").text)).fetchone()
            return await self._statuses(conn, table_exists=bool(row and row["exists"]))

    async def verify(self) -> list[MigrationStatus]:
        """Только проблемы: изменённые, отсутствующие и внеочередные миграции. Пустой список = БД соответствует коду."""
        return [s for s in await self.status() if s.state in BLOCKING]

    # ------------------------------------------------------------ внутреннее

    async def _connect(self) -> AsyncConnection[DictRow]:
        return await AsyncConnection.connect(self._conninfo, autocommit=True, row_factory=dict_row)

    async def _acquire_lock(self, conn: AsyncConnection[DictRow]) -> None:
        deadline = time.monotonic() + self._lock_timeout_s
        while True:
            row = await (
                await conn.execute("SELECT pg_try_advisory_lock(%(key)s) AS locked", {"key": LOCK_KEY})
            ).fetchone()
            if row and row["locked"]:
                return
            if time.monotonic() >= deadline:
                raise MigrationError(f"another migration run holds the lock for more than {self._lock_timeout_s} s")
            _log.info("waiting for the migration lock")
            await asyncio.sleep(LOCK_POLL_S)

    @staticmethod
    async def _apply(conn: AsyncConnection[DictRow], migration: Migration) -> None:
        async with conn.transaction():
            await migration.up(conn)
            await conn.execute(
                _sql.read("insert_applied.sql").text,
                {
                    "version": migration.version(),
                    "description": migration.description,
                    "checksum": migration.checksum(),
                },
            )

    async def _execute(self, conn: AsyncConnection[DictRow], script: str) -> None:
        await conn.execute(_sql.read(script).text)

    async def _statuses(self, conn: AsyncConnection[DictRow], *, table_exists: bool) -> list[MigrationStatus]:
        applied: dict[int, dict[str, Any]] = {}
        if table_exists:
            cursor = await conn.execute(_sql.read("select_applied.sql").text)
            applied = {row["version"]: row for row in await cursor.fetchall()}
        known = {m.version(): m for m in self._migrations}
        latest_applied = max(applied, default=0)
        statuses: list[MigrationStatus] = []
        for version in sorted(known.keys() | applied.keys()):
            migration, record = known.get(version), applied.get(version)
            if record is None and migration is not None:
                state = State.OUT_OF_ORDER if version < latest_applied else State.PENDING
                statuses.append(MigrationStatus(version, migration.name(), state))
            elif migration is None and record is not None:
                statuses.append(MigrationStatus(version, record["description"], State.MISSING, record["applied_at"]))
            elif migration is not None and record is not None:
                state = State.APPLIED if record["checksum"] == migration.checksum() else State.CHANGED
                statuses.append(MigrationStatus(version, migration.name(), state, record["applied_at"]))
        return statuses


async def _release_lock(conn: AsyncConnection[DictRow]) -> None:
    # Закрытие сессии всё равно снимает блокировку; неудачный unlock не должен скрыть исходную ошибку.
    try:
        await conn.execute("SELECT pg_advisory_unlock(%(key)s)", {"key": LOCK_KEY})
    except psycopg.Error:
        _log.warning("could not release the migration lock explicitly; it is released with the session", exc_info=True)


def _describe(broken: Sequence[MigrationStatus]) -> str:
    lines = [
        (
            "the database does not match the code; never edit an applied migration, and give a new migration"
            " a version newer than every applied one (rename Mg<timestamp> to the current time):"
        )
    ]
    lines += [f"  {s.version} {s.name}: {s.state.value}" for s in broken]
    return "\n".join(lines)

"""Async-исполнитель PostgreSQL поверх пула ``psycopg_pool`` (аналог ``DbExecutor`` в md-common).

- Вне транзакции каждый вызов берёт соединение из пула и делает commit при его возврате.
- Внутри ``async with executor.transaction():`` каждый вызов переиспользует одно соединение, поэтому методы DAO
  складываются в одну транзакцию, которой владеет бизнес-слой (architecture.md §4, business). Вложенные блоки —
  savepoint'ы.
- Транзакция принадлежит asyncio-задаче, которая её открыла. Задачи, порождённые внутри блока (``gather``,
  ``create_task``), наследуют контекст, но не должны использовать его соединение: параллельные savepoint'ы на одном
  соединении ломаются, а задача, пережившая блок, использовала бы соединение, уже возвращённое в пул ->
  ``RuntimeError``.
- Запросы медленнее ``postgres.slow_query_ms`` логируются с именем скрипта, но никогда со значениями параметров.
"""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import AsyncIterator, Mapping
from contextlib import asynccontextmanager
from contextvars import ContextVar
from typing import Any

from psycopg import AsyncConnection, AsyncCursor
from psycopg.rows import DictRow, dict_row
from psycopg_pool import AsyncConnectionPool
from wse_settings.sections import PostgresSettings

from wse_common.db.conninfo import make_conninfo
from wse_common.db.sql_reader import SqlScript

type Params = Mapping[str, Any] | None
type Query = SqlScript | str
type _Tx = tuple[AsyncConnection[DictRow], asyncio.Task[Any] | None]

_log = logging.getLogger(__name__)


class DbExecutor:
    def __init__(self, pool: AsyncConnectionPool[AsyncConnection[DictRow]], *, slow_query_ms: int) -> None:
        self._pool = pool
        self._slow_query_ms = slow_query_ms
        # На каждый исполнитель: два исполнителя (напр. две БД в тестах) никогда не делят транзакцию.
        self._current: ContextVar[_Tx | None] = ContextVar(f"wse_db_tx_{id(self)}", default=None)

    @classmethod
    async def open(
        cls, settings: PostgresSettings, *, application_name: str, database: str | None = None
    ) -> DbExecutor:
        """Создать и открыть пул; сразу падает, если PostgreSQL недоступен (warmup, architecture.md §4 host)."""
        pool: AsyncConnectionPool[AsyncConnection[DictRow]] = AsyncConnectionPool(
            make_conninfo(settings, application_name=application_name, database=database),
            connection_class=AsyncConnection[DictRow],
            kwargs={"row_factory": dict_row},
            min_size=settings.pool_min_size,
            max_size=settings.pool_max_size,
            timeout=settings.connect_timeout_s,
            name=application_name,
            open=False,
        )
        await pool.open(wait=True, timeout=settings.connect_timeout_s)
        return cls(pool, slow_query_ms=settings.slow_query_ms)

    async def close(self) -> None:
        await self._pool.close()

    async def fetch_all(self, query: Query, params: Params = None) -> list[dict[str, Any]]:
        async with self._connection() as conn:
            cursor = await self._run(conn, query, params)
            return await cursor.fetchall()

    async def fetch_one(self, query: Query, params: Params = None) -> dict[str, Any] | None:
        async with self._connection() as conn:
            cursor = await self._run(conn, query, params)
            return await cursor.fetchone()

    async def execute(self, query: Query, params: Params = None) -> int:
        """Выполнить statement, вернуть число затронутых строк."""
        async with self._connection() as conn:
            cursor = await self._run(conn, query, params)
            return cursor.rowcount

    @asynccontextmanager
    async def transaction(self) -> AsyncIterator[None]:
        current = self._owned_transaction()
        if current is not None:
            async with current.transaction():  # вложенная -> savepoint
                yield
            return
        async with self._pool.connection() as conn, conn.transaction():
            token = self._current.set((conn, asyncio.current_task()))
            try:
                yield
            finally:
                self._current.reset(token)

    def _owned_transaction(self) -> AsyncConnection[DictRow] | None:
        current = self._current.get()
        if current is None:
            return None
        conn, owner = current
        if owner is not asyncio.current_task():
            raise RuntimeError("DbExecutor transaction used from another asyncio task; open one transaction per task")
        return conn

    @asynccontextmanager
    async def _connection(self) -> AsyncIterator[AsyncConnection[DictRow]]:
        current = self._owned_transaction()
        if current is not None:
            yield current
        else:
            async with self._pool.connection() as conn:
                yield conn

    async def _run(self, conn: AsyncConnection[DictRow], query: Query, params: Params) -> AsyncCursor[DictRow]:
        name, text = (query.name, query.text) if isinstance(query, SqlScript) else ("inline", query)
        started = time.perf_counter()
        # Текст SQL берётся из файлов пакета или констант кода, никогда из пользовательского ввода;
        # значения — через params.
        cursor = await conn.execute(text, params)
        elapsed_ms = (time.perf_counter() - started) * 1000
        if self._slow_query_ms and elapsed_ms >= self._slow_query_ms:
            _log.warning("slow query", extra={"query": name, "elapsed_ms": round(elapsed_ms, 1)})
        return cursor

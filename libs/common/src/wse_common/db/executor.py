"""Async PostgreSQL executor over a ``psycopg_pool`` pool (analogue of ``DbExecutor`` in md-common).

- Outside a transaction every call takes a pooled connection and commits when it returns it.
- Inside ``async with executor.transaction():`` every call reuses the same connection, so DAO methods compose
  into one transaction owned by the business layer (architecture.md §4, business). Nested blocks are savepoints.
- A transaction belongs to the asyncio task that opened it. Tasks spawned inside the block (``gather``,
  ``create_task``) inherit the context but must not use its connection: concurrent savepoints on one connection
  break, and a task outliving the block would use a connection already returned to the pool -> ``RuntimeError``.
- Queries slower than ``postgres.slow_query_ms`` are logged with the script name, never with parameter values.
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
        # Per executor: two executors (e.g. two databases in tests) never share a transaction.
        self._current: ContextVar[_Tx | None] = ContextVar(f"wse_db_tx_{id(self)}", default=None)

    @classmethod
    async def open(
        cls, settings: PostgresSettings, *, application_name: str, database: str | None = None
    ) -> DbExecutor:
        """Create and open the pool; fails fast if PostgreSQL is unreachable (warmup, architecture.md §4 host)."""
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
        """Run a statement, return the number of affected rows."""
        async with self._connection() as conn:
            cursor = await self._run(conn, query, params)
            return cursor.rowcount

    @asynccontextmanager
    async def transaction(self) -> AsyncIterator[None]:
        current = self._owned_transaction()
        if current is not None:
            async with current.transaction():  # nested -> savepoint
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
        # SQL text comes from package files or code constants, never from user input; values go through params.
        cursor = await conn.execute(text, params)
        elapsed_ms = (time.perf_counter() - started) * 1000
        if self._slow_query_ms and elapsed_ms >= self._slow_query_ms:
            _log.warning("slow query", extra={"query": name, "elapsed_ms": round(elapsed_ms, 1)})
        return cursor

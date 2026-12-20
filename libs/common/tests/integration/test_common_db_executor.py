from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator

import pytest
from wse_common.db import DbExecutor, SqlScript
from wse_settings.sections import PostgresSettings


class BoomError(Exception):
    pass


@pytest.fixture
async def executor(pg_database: PostgresSettings) -> AsyncIterator[DbExecutor]:
    db = await DbExecutor.open(pg_database, application_name="wse-tests")
    await db.execute("CREATE TABLE items (id BIGSERIAL PRIMARY KEY, name TEXT UNIQUE NOT NULL)")
    yield db
    await db.close()


async def names(db: DbExecutor) -> list[str]:
    return [row["name"] for row in await db.fetch_all("SELECT name FROM items ORDER BY name")]


async def test_statement_outside_transaction_is_committed(executor: DbExecutor) -> None:
    affected = await executor.execute("INSERT INTO items (name) VALUES (%(name)s)", {"name": "a"})
    assert affected == 1
    assert await names(executor) == ["a"]


async def test_transaction_commits_all_statements(executor: DbExecutor) -> None:
    async with executor.transaction():
        await executor.execute("INSERT INTO items (name) VALUES ('a')")
        await executor.execute("INSERT INTO items (name) VALUES ('b')")
    assert await names(executor) == ["a", "b"]


async def test_exception_rolls_back_the_whole_transaction(executor: DbExecutor) -> None:
    with pytest.raises(BoomError):
        async with executor.transaction():
            await executor.execute("INSERT INTO items (name) VALUES ('a')")
            raise BoomError
    assert await names(executor) == []


async def test_nested_transaction_is_a_savepoint(executor: DbExecutor) -> None:
    async with executor.transaction():
        await executor.execute("INSERT INTO items (name) VALUES ('outer')")
        with pytest.raises(BoomError):
            async with executor.transaction():
                await executor.execute("INSERT INTO items (name) VALUES ('inner')")
                raise BoomError
    assert await names(executor) == ["outer"]


async def test_statements_in_transaction_see_uncommitted_changes(executor: DbExecutor) -> None:
    async with executor.transaction():
        await executor.execute("INSERT INTO items (name) VALUES ('a')")
        row = await executor.fetch_one("SELECT count(*) AS n FROM items")
        assert row == {"n": 1}


async def test_fetch_one_returns_none_when_no_rows(executor: DbExecutor) -> None:
    assert await executor.fetch_one(SqlScript("reading/none.sql", "SELECT name FROM items WHERE id = -1")) is None


async def test_slow_query_is_logged_with_script_name(
    pg_database: PostgresSettings, caplog: pytest.LogCaptureFixture
) -> None:
    db = await DbExecutor.open(pg_database.model_copy(update={"slow_query_ms": 1}), application_name="wse-tests")
    try:
        await db.execute(SqlScript("reading/sleep.sql", "SELECT pg_sleep(0.05)"))
    finally:
        await db.close()
    slow = [r for r in caplog.records if r.getMessage() == "slow query"]
    assert slow
    assert slow[0].__dict__["query"] == "reading/sleep.sql"


async def test_statement_timeout_is_applied(pg_database: PostgresSettings) -> None:
    db = await DbExecutor.open(
        pg_database.model_copy(update={"statement_timeout_ms": 100}), application_name="wse-tests"
    )
    try:
        row = await db.fetch_one("SHOW statement_timeout")
    finally:
        await db.close()
    assert row == {"statement_timeout": "100ms"}


async def test_transaction_cannot_be_shared_with_child_tasks(executor: DbExecutor) -> None:
    async with executor.transaction():
        with pytest.raises(RuntimeError, match="another asyncio task"):
            await asyncio.gather(executor.execute("SELECT 1"), executor.execute("SELECT 2"))


async def test_independent_tasks_use_independent_connections(executor: DbExecutor) -> None:
    async def insert(name: str) -> None:
        async with executor.transaction():
            await executor.execute("INSERT INTO items (name) VALUES (%(name)s)", {"name": name})

    await asyncio.gather(insert("a"), insert("b"))
    assert await names(executor) == ["a", "b"]

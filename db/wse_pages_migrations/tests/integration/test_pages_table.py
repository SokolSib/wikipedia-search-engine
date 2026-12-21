"""Migration ``CreateTable_Pages``: the table of the course assignment on an empty database, repeated ``up`` is a no-op."""

from __future__ import annotations

import psycopg
import pytest
from wse_common.db import make_conninfo
from wse_pages_migrations.discovery import discover
from wse_pages_migrations.runner import MigrationRunner
from wse_settings.sections import PostgresSettings

# Exactly the columns of the assignment (go-1 decision D-go1-1 A).
EXPECTED_COLUMNS = [
    ("id", "bigint", "NO"),
    ("url", "text", "NO"),
    ("title", "text", "YES"),
    ("html", "text", "NO"),
    ("status", "integer", "YES"),
    ("created_at", "timestamp without time zone", "YES"),
]


@pytest.fixture
def conninfo(pg_database: PostgresSettings) -> str:
    return make_conninfo(pg_database, application_name="wse-tests")


def columns(conninfo: str) -> list[tuple[object, ...]]:
    with psycopg.connect(conninfo) as conn:
        return conn.execute(
            "SELECT column_name, data_type, is_nullable FROM information_schema.columns "
            "WHERE table_schema = 'public' AND table_name = 'pages' ORDER BY ordinal_position"
        ).fetchall()


async def test_pages_table_matches_the_assignment(conninfo: str) -> None:
    applied = await MigrationRunner(conninfo, discover(), lock_timeout_s=5).up()

    assert "Mg20261221120000_CreateTable_Pages" in [m.name() for m in applied]
    assert columns(conninfo) == EXPECTED_COLUMNS


async def test_second_up_is_a_no_op_and_keeps_rows(conninfo: str) -> None:
    runner = MigrationRunner(conninfo, discover(), lock_timeout_s=5)
    await runner.up()
    with psycopg.connect(conninfo) as conn:
        conn.execute("INSERT INTO pages (url, html) VALUES ('https://en.wikipedia.org/wiki/A', '<html/>')")

    assert await runner.up() == []
    with psycopg.connect(conninfo) as conn:
        assert conn.execute("SELECT count(*) FROM pages").fetchone() == (1,)


async def test_url_is_unique(conninfo: str) -> None:
    await MigrationRunner(conninfo, discover(), lock_timeout_s=5).up()
    insert = "INSERT INTO pages (url, html) VALUES ('https://en.wikipedia.org/wiki/A', '<html/>') ON CONFLICT (url) DO NOTHING"
    with psycopg.connect(conninfo) as conn:
        first = conn.execute(insert).rowcount
        second = conn.execute(insert).rowcount

    assert (first, second) == (1, 0)

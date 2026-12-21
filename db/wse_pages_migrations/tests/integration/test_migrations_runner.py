from __future__ import annotations

import asyncio
import logging
from collections.abc import Iterator
from pathlib import Path

import psycopg
import pytest
from migration_package import MigrationPackage
from wse_common.db import make_conninfo
from wse_pages_migrations import cli
from wse_pages_migrations.discovery import discover
from wse_pages_migrations.migration import MigrationError
from wse_pages_migrations.runner import LOCK_KEY, MigrationRunner, State
from wse_settings.sections import PostgresSettings

FIRST = "Mg20261221000001_CreateTable_Demo"
SECOND = "Mg20261221000002_AddColumn_Demo"


@pytest.fixture
def pkg(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> MigrationPackage:
    monkeypatch.syspath_prepend(str(tmp_path))
    package = MigrationPackage(tmp_path)
    package.add(FIRST, sql="-- demo table\nCREATE TABLE demo (id BIGINT PRIMARY KEY);\n")
    package.add(
        SECOND, sql="ALTER TABLE demo ADD COLUMN name TEXT;\nCOMMENT ON COLUMN demo.name IS 'two statements';\n"
    )
    return package


@pytest.fixture
def conninfo(pg_database: PostgresSettings) -> str:
    return make_conninfo(pg_database, application_name="wse-tests")


def runner(conninfo: str, pkg: MigrationPackage, lock_timeout_s: float = 5) -> MigrationRunner:
    return MigrationRunner(conninfo, discover(pkg.name), lock_timeout_s=lock_timeout_s)


def query(conninfo: str, sql: str) -> list[tuple[object, ...]]:
    with psycopg.connect(conninfo) as conn:
        return conn.execute(sql).fetchall()


async def test_up_on_empty_database_applies_all_in_order(conninfo: str, pkg: MigrationPackage) -> None:
    applied = await runner(conninfo, pkg).up()

    assert [m.name() for m in applied] == [FIRST, SECOND]
    assert query(conninfo, "SELECT version FROM version_info ORDER BY version") == [
        (20261221000001,),
        (20261221000002,),
    ]
    assert query(conninfo, "SELECT column_name FROM information_schema.columns WHERE table_name='demo' ORDER BY 1") == [
        ("id",),
        ("name",),
    ]


async def test_second_up_is_a_no_op(conninfo: str, pkg: MigrationPackage) -> None:
    await runner(conninfo, pkg).up()
    assert await runner(conninfo, pkg).up() == []


async def test_status_before_and_after_up(conninfo: str, pkg: MigrationPackage) -> None:
    before = await runner(conninfo, pkg).status()
    await runner(conninfo, pkg).up()
    after = await runner(conninfo, pkg).status()

    assert [s.state for s in before] == [State.PENDING, State.PENDING]
    assert [s.state for s in after] == [State.APPLIED, State.APPLIED]
    assert query(conninfo, "SELECT to_regclass('public.version_info') IS NOT NULL") == [(True,)]


async def test_status_does_not_create_the_version_table(conninfo: str, pkg: MigrationPackage) -> None:
    await runner(conninfo, pkg).status()
    assert query(conninfo, "SELECT to_regclass('public.version_info') IS NULL") == [(True,)]


async def test_edited_applied_migration_is_detected_and_blocks_up(conninfo: str, pkg: MigrationPackage) -> None:
    await runner(conninfo, pkg).up()
    pkg.add(FIRST, sql="CREATE TABLE demo (id BIGINT PRIMARY KEY, extra TEXT);\n")

    problems = await runner(conninfo, pkg).verify()

    assert [(s.name, s.state) for s in problems] == [(FIRST, State.CHANGED)]
    with pytest.raises(MigrationError, match=f"{FIRST}: changed"):
        await runner(conninfo, pkg).up()


async def test_migration_missing_in_code_is_detected(conninfo: str, pkg: MigrationPackage) -> None:
    await runner(conninfo, pkg).up()
    with psycopg.connect(conninfo, autocommit=True) as conn:
        conn.execute("INSERT INTO version_info (version, description, checksum) VALUES (20200101000000, 'gone', 'x')")

    problems = await runner(conninfo, pkg).verify()

    assert [(s.version, s.state) for s in problems] == [(20200101000000, State.MISSING)]


async def test_migration_older_than_applied_is_never_applied(conninfo: str, pkg: MigrationPackage) -> None:
    await runner(conninfo, pkg).up()
    late = "Mg20261221000000_CreateTable_Late"  # напр. ветку влили после того, как более новые миграции применены
    pkg.add(late, sql="CREATE TABLE late (id INT);\n")

    states = {s.name: s.state for s in await runner(conninfo, pkg).status()}
    problems = await runner(conninfo, pkg).verify()

    assert states[late] is State.OUT_OF_ORDER
    assert [(s.name, s.state) for s in problems] == [(late, State.OUT_OF_ORDER)]
    with pytest.raises(MigrationError, match=f"{late}: out-of-order"):
        await runner(conninfo, pkg).up()
    assert query(conninfo, "SELECT to_regclass('public.late') IS NULL") == [(True,)]


async def test_failed_migration_is_rolled_back_and_not_recorded(conninfo: str, pkg: MigrationPackage) -> None:
    pkg.add("Mg20261221000003_CreateTable_Broken", sql="CREATE TABLE broken (id INT);\nSELEC 1;\n")

    with pytest.raises(MigrationError, match="Mg20261221000003_CreateTable_Broken failed and was rolled back"):
        await runner(conninfo, pkg).up()

    assert query(conninfo, "SELECT max(version) FROM version_info") == [(20261221000002,)]
    assert query(conninfo, "SELECT to_regclass('public.broken') IS NULL") == [(True,)]


async def test_waits_for_lock_and_gives_up_after_timeout(conninfo: str, pkg: MigrationPackage) -> None:
    with psycopg.connect(conninfo, autocommit=True) as holder:
        holder.execute("SELECT pg_advisory_lock(%s)", (LOCK_KEY,))
        with pytest.raises(MigrationError, match="holds the lock"):
            await runner(conninfo, pkg, lock_timeout_s=1).up()


async def test_concurrent_runs_apply_each_migration_once(conninfo: str, pkg: MigrationPackage) -> None:
    results = await asyncio.gather(runner(conninfo, pkg).up(), runner(conninfo, pkg).up())

    assert sorted(len(r) for r in results) == [0, 2]
    assert query(conninfo, "SELECT count(*) FROM version_info") == [(2,)]


@pytest.fixture
def cli_env(pg_database: PostgresSettings, monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.chdir(Path(__file__).parents[4])  # корень репозитория: config/ находится от cwd
    for key in ("host", "port", "user", "database"):
        monkeypatch.setenv(f"MIGRATIONS__POSTGRES__{key.upper()}", str(getattr(pg_database, key)))
    monkeypatch.setenv("MIGRATIONS__LOGGING__FORMAT", "text")
    root = logging.getLogger()
    handlers, level = list(root.handlers), root.level
    yield
    root.handlers[:] = handlers  # CLI настраивает логирование на весь процесс
    root.setLevel(level)


def test_cli_up_and_verify_on_real_versions(cli_env: None, capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["up"]) == 0
    assert cli.main(["verify"]) == 0
    assert "matches the code" in capsys.readouterr().out


def test_cli_exits_1_when_database_is_unreachable(cli_env: None, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MIGRATIONS__POSTGRES__PORT", "1")  # там никто не слушает
    monkeypatch.setenv("MIGRATIONS__POSTGRES__CONNECT_TIMEOUT_S", "2")
    assert cli.main(["status"]) == 1

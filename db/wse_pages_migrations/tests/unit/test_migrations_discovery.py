from __future__ import annotations

import sys
from pathlib import Path

import pytest
from migration_package import MigrationPackage
from wse_pages_migrations.discovery import discover
from wse_pages_migrations.migration import Migration, MigrationError


@pytest.fixture
def pkg(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> MigrationPackage:
    monkeypatch.syspath_prepend(str(tmp_path))
    return MigrationPackage(tmp_path)


def test_real_versions_package_is_valid() -> None:
    assert all(isinstance(m, Migration) for m in discover())


def test_migrations_are_ordered_by_version(pkg: MigrationPackage) -> None:
    pkg.add("Mg20261221000002_AddColumn_Pages")
    pkg.add("Mg20261221000001_CreateTable_Pages")

    found = discover(pkg.name)

    assert [m.version() for m in found] == [20261221000001, 20261221000002]


@pytest.mark.parametrize(
    ("setup", "message"),
    [
        (lambda p: p.write("create_pages.py", "X = 1\n"), "module name must be Mg<yyyyMMddHHmmss>"),
        (lambda p: p.write("Mg20261221000001_CreateTable_Pages.py", "def broken(:\n"), "cannot import: SyntaxError"),
        (lambda p: p.write("Mg20261221000001_CreateTable_Pages.py", "X = 1\n"), "must define class"),
        (lambda p: p.add("Mg20261221000001_CreateTable_Pages", description=" "), "description is empty"),
        (lambda p: p.write("y2026/__init__.py", ""), "no sub-packages"),
        (lambda p: p.write("scripts/Mg20261221000009_Orphan_Script.sql", "SELECT 1;"), "no migration class"),
    ],
    ids=["bad-name", "syntax-error", "no-class", "empty-description", "sub-package", "orphan-script"],
)
def test_convention_violations_are_reported(pkg: MigrationPackage, setup: object, message: str) -> None:
    setup(pkg)  # type: ignore[operator]
    with pytest.raises(MigrationError, match=message):
        discover(pkg.name)


def test_duplicate_versions_are_reported(pkg: MigrationPackage) -> None:
    pkg.add("Mg20261221000001_CreateTable_Pages")
    pkg.add("Mg20261221000001_CreateTable_Other")
    with pytest.raises(MigrationError, match="version 20261221000001 already used"):
        discover(pkg.name)


def test_all_problems_are_reported_together(pkg: MigrationPackage) -> None:
    pkg.write("bad.py", "")
    pkg.add("Mg20261221000001_CreateTable_Pages", description="")
    with pytest.raises(MigrationError) as error:
        discover(pkg.name)
    assert "bad: module name" in str(error.value)
    assert "description is empty" in str(error.value)


def test_checksum_ignores_line_endings_and_tracks_content(pkg: MigrationPackage) -> None:
    script = pkg.add("Mg20261221000001_CreateTable_Pages", sql="SELECT 1;\nSELECT 2;\n")
    (migration,) = discover(pkg.name)
    original = migration.checksum()

    script.write_bytes(b"SELECT 1;\r\nSELECT 2;\r\n")
    assert migration.checksum() == original

    script.write_text("SELECT 1;\nSELECT 3;\n", encoding="utf-8")
    assert migration.checksum() != original


def test_version_requires_conventional_class_name() -> None:
    class NotAMigrationName(Migration):
        description = "x"

    with pytest.raises(MigrationError, match="name must be"):
        NotAMigrationName.version()


DATA_MIGRATION = """from typing import Any

from psycopg import AsyncConnection
from wse_pages_migrations.migration import Migration


class Mg20261221000001_Seed_Demo(Migration):
    description = "data migration: script plus code"

    async def up(self, conn: AsyncConnection[Any]) -> None:
        await super().up(conn)
        await conn.execute("{statement}")
"""


def test_checksum_of_overridden_up_tracks_class_source(pkg: MigrationPackage) -> None:
    name = "Mg20261221000001_Seed_Demo"
    pkg.add(name, sql="CREATE TABLE demo (id INT);\n")
    pkg.write(f"{name}.py", DATA_MIGRATION.format(statement="SELECT 1"))
    original = discover(pkg.name)[0].checksum()

    pkg.write(f"{name}.py", DATA_MIGRATION.format(statement="SELECT 2"))  # скрипт не изменён, код изменён
    module = sys.modules.pop(f"{pkg.name}.{name}")
    del module
    assert discover(pkg.name)[0].checksum() != original


def test_checksum_of_script_only_migration_ignores_class_source(pkg: MigrationPackage) -> None:
    name = "Mg20261221000001_CreateTable_Pages"
    pkg.add(name, sql="SELECT 1;\n")
    original = discover(pkg.name)[0].checksum()

    pkg.add(name, sql="SELECT 1;\n", description="reworded description")
    sys.modules.pop(f"{pkg.name}.{name}")
    assert discover(pkg.name)[0].checksum() == original

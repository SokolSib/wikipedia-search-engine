from __future__ import annotations

import uuid
from pathlib import Path

import pytest
from wse_common.db import SqlScriptNotFoundError, SqlScriptReader


@pytest.fixture
def package(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> str:
    name = f"fake_dal_{uuid.uuid4().hex[:8]}"
    root = tmp_path / name
    (root / "scripts" / "reading").mkdir(parents=True)
    (root / "scripts" / "writing").mkdir()
    (root / "__init__.py").write_text("", encoding="utf-8")
    (root / "scripts" / "reading" / "get_page.sql").write_text("SELECT 1;\n", encoding="utf-8")
    (root / "scripts" / "writing" / "insert_page.sql").write_text("SELECT 2;\n", encoding="utf-8")
    (root / "scripts" / "notes.txt").write_text("not sql", encoding="utf-8")
    monkeypatch.syspath_prepend(str(tmp_path))
    return name


def test_reads_script_by_relative_name(package: str) -> None:
    script = SqlScriptReader(package).read("reading/get_page.sql")
    assert script.name == "reading/get_page.sql"
    assert script.text == "SELECT 1;\n"


def test_lists_only_sql_files_recursively(package: str) -> None:
    assert SqlScriptReader(package).names() == ["reading/get_page.sql", "writing/insert_page.sql"]


def test_missing_script_names_package_and_path(package: str) -> None:
    with pytest.raises(SqlScriptNotFoundError, match=rf"{package}/scripts/reading/absent\.sql"):
        SqlScriptReader(package).read("reading/absent.sql")


def test_scripts_are_cached(package: str) -> None:
    reader = SqlScriptReader(package)
    assert reader.read("reading/get_page.sql") is reader.read("reading/get_page.sql")


def test_missing_folder_has_no_scripts(package: str) -> None:
    assert SqlScriptReader(package, folder="absent").names() == []

"""Every ``.sql`` of a workspace package ends up in its wheel (analogue of the ``sql-embedded-resource`` check)."""

from __future__ import annotations

import shutil
import subprocess
import zipfile
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).parents[1]
PACKAGES = sorted(
    p.parent for p in REPO_ROOT.glob("*/*/pyproject.toml") if p.parent.parent.name in {"libs", "db", "services"}
)


def test_workspace_packages_are_found() -> None:
    assert {p.name for p in PACKAGES} >= {"settings", "common", "contracts", "wse_pages_migrations"}


@pytest.mark.parametrize("package", PACKAGES, ids=[p.name for p in PACKAGES])
def test_sql_files_are_packaged(package: Path, tmp_path: Path) -> None:
    sources = {p.relative_to(package / "src").as_posix() for p in (package / "src").rglob("*.sql")}
    if not sources:
        pytest.skip("no SQL in this package")
    uv = shutil.which("uv")
    assert uv, "uv is required to build wheels"
    subprocess.run([uv, "build", "--wheel", "--out-dir", str(tmp_path), str(package)], check=True, capture_output=True)  # noqa: S603

    (wheel,) = tmp_path.glob("*.whl")
    with zipfile.ZipFile(wheel) as archive:
        packaged = {name for name in archive.namelist() if name.endswith(".sql")}
    assert sources - packaged == set()

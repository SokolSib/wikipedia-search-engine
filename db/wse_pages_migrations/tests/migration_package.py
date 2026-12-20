"""Builds a throwaway migrations package on disk for tests (the real ``versions/`` is empty in go 0)."""

from __future__ import annotations

import uuid
from pathlib import Path

CLASS_TEMPLATE = """from wse_pages_migrations.migration import Migration


class {name}(Migration):
    description = "{description}"
"""


class MigrationPackage:
    def __init__(self, parent: Path) -> None:
        self.name = f"fake_migrations_{uuid.uuid4().hex[:8]}"
        self.root = parent / self.name
        (self.root / "scripts").mkdir(parents=True)
        (self.root / "__init__.py").write_text("", encoding="utf-8")

    def add(self, name: str, sql: str | None = "SELECT 1;", description: str = "test migration") -> Path:
        (self.root / f"{name}.py").write_text(CLASS_TEMPLATE.format(name=name, description=description), "utf-8")
        script = self.root / "scripts" / f"{name}.sql"
        if sql is not None:
            script.write_text(sql, encoding="utf-8")
        return script

    def write(self, relative: str, text: str) -> None:
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

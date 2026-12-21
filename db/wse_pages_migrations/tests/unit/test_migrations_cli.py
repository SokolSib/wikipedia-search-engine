"""CLI exit codes: a database error is one log line and exit code 1, never a traceback with exit code 1 by accident."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import psycopg
import pytest
from wse_pages_migrations import cli

CONFIG_DIR = Path(__file__).parents[4] / "config"


class FailingRunner:
    """Stands in for ``MigrationRunner``: every command raises the given error."""

    def __init__(self, error: Exception) -> None:
        self.error = error

    async def up(self) -> None:
        raise self.error

    async def status(self) -> list[Any]:
        raise self.error

    async def verify(self) -> list[Any]:
        raise self.error


@pytest.mark.parametrize("command", ["up", "status", "verify"])
@pytest.mark.parametrize(
    ("error", "message"),
    [
        (psycopg.OperationalError("connection refused"), "cannot reach PostgreSQL"),
        (psycopg.errors.InsufficientPrivilege("permission denied for schema public"), "database error: "),
    ],
)
def test_database_errors_exit_1_with_a_log_line(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture, command: str, error: Exception, message: str
) -> None:
    monkeypatch.setenv("WSE_CONFIG_DIR", str(CONFIG_DIR))
    monkeypatch.setenv("PG_PASSWORD", "placeholder")
    monkeypatch.setattr(cli, "configure_logging", lambda settings: None)  # keep pytest's log capture handler
    monkeypatch.setattr(cli, "MigrationRunner", lambda *args, **kwargs: FailingRunner(error))

    assert cli.main([command]) == 1
    assert message in caplog.text

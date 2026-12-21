"""``python -m wse_pages_migrations up | status | verify``.

Exit codes: 0 — ok; 1 — migrations invalid, a migration failed, the database is unreachable or does not match
the code; 2 — configuration error.
"""

from __future__ import annotations

import argparse
import logging
import sys
from collections.abc import Sequence

import psycopg
from wse_common.aio import run
from wse_common.db import make_conninfo
from wse_common.logging import configure_logging
from wse_settings import ConfigError, load_settings, log_snapshot

from wse_pages_migrations.discovery import discover
from wse_pages_migrations.migration import MigrationError
from wse_pages_migrations.runner import MigrationRunner, MigrationStatus
from wse_pages_migrations.settings import SERVICE_NAME, MigrationsSettings

_log = logging.getLogger("wse_pages_migrations")


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m wse_pages_migrations", description="Migrations of the pages DB")
    parser.add_argument("command", choices=["up", "status", "verify"])
    args = parser.parse_args(argv)

    try:
        loaded = load_settings(SERVICE_NAME, MigrationsSettings)
    except ConfigError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    settings = loaded.settings
    configure_logging(settings.logging)
    log_snapshot(_log, loaded)

    try:
        runner = MigrationRunner(
            make_conninfo(settings.postgres, application_name="wse-pages-migrations"),
            discover(),
            lock_timeout_s=settings.migrations.lock_timeout_s,
        )
        if args.command == "up":
            run(runner.up())
            return 0
        statuses = run(runner.status() if args.command == "status" else runner.verify())
    except MigrationError as exc:
        _log.error(str(exc))
        return 1
    except psycopg.OperationalError:
        _log.exception("cannot reach PostgreSQL")
        return 1
    except psycopg.Error as exc:  # e.g. no rights to create the table, a broken migration's SQL: one line, exit 1
        _log.error("database error: %s: %s", type(exc).__name__, str(exc).strip())
        return 1
    print(_format(statuses) if statuses else "ok: the database matches the code")
    return 1 if args.command == "verify" and statuses else 0


def _format(statuses: Sequence[MigrationStatus]) -> str:
    return "\n".join(
        f"{s.version}  {s.state.value:<12} {s.name}" + (f"  ({s.applied_at:%Y-%m-%d %H:%M})" if s.applied_at else "")
        for s in statuses
    )

"""``python -m wse_indexer`` — one indexer run (one-shot container in docker compose).

Exit codes:
0 — new index built and the alias switched (a failed cleanup of old versions is only a warning); JSON report on stdout.
1 — the run failed (PostgreSQL or Elasticsearch unreachable, embedding-service not ready in time, a vector not received
    or of the wrong size, another run in progress, documents failed, nothing to
    index, alias name taken by an index, the switch rejected): the alias still points at the previous version and the
    new index is deleted. Exception: the ``_aliases`` request got no answer or a 5xx — its outcome is unknown, the
    new index is kept; check ``GET _alias/<alias>``.
2 — configuration error.
130 — interrupted (Ctrl+C / SIGTERM): before the switch the new index is deleted; the log says whether it switched
      (interrupted while the ``_aliases`` request was in flight: outcome unknown, check ``GET _alias/<alias>``).
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import signal
import sys
from collections.abc import Sequence

import psycopg
from wse_common.aio import run
from wse_common.logging import configure_logging
from wse_settings import ConfigError, load_settings, log_snapshot

from wse_indexer.domain.errors import IndexerError
from wse_indexer.domain.report import IndexReport
from wse_indexer.host.container import build_container
from wse_indexer.host.settings import SERVICE_NAME, IndexerSettings, config_warnings

_log = logging.getLogger("wse_indexer")
EXIT_INTERRUPTED = 130


def main(argv: Sequence[str] | None = None) -> int:

    parser = argparse.ArgumentParser(
        prog="python -m wse_indexer", description="Index pages from PostgreSQL into Elasticsearch"
    )
    parser.parse_args(argv)

    try:
        loaded = load_settings(SERVICE_NAME, IndexerSettings)
    except ConfigError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    settings = loaded.settings
    configure_logging(settings.logging)
    log_snapshot(_log, loaded)
    for warning in config_warnings(settings):
        _log.warning("configuration: %s", warning)

    report = IndexReport(alias=settings.index.alias)
    try:
        run(index(settings, report))
    except IndexerError as exc:
        _log.error("indexing failed: %s", exc)
        return 1
    except psycopg.OperationalError:
        _log.exception("cannot reach PostgreSQL")
        return 1
    except KeyboardInterrupt, asyncio.CancelledError:
        if report.switched:
            _log.warning("interrupted after the alias switch: %s serves, old versions may remain", report.index)
        elif report.switch_sent:  # the request may have been applied: the new index is kept
            _log.warning("interrupted during the alias switch: outcome unknown, check GET _alias/%s", report.alias)
        else:
            _log.warning("interrupted: the alias still points at the previous index")
        return EXIT_INTERRUPTED
    print(json.dumps(report.summary(), ensure_ascii=False, indent=2))
    return 0


async def index(settings: IndexerSettings, report: IndexReport) -> None:
    """Fills ``report`` in place, so an interrupted run can still tell whether the alias was switched."""
    _cancel_on_sigterm()
    async with build_container(settings) as container:
        await container.indexer.run(report)


def _cancel_on_sigterm() -> None:
    """``docker stop`` sends SIGTERM: cancel the run task (POSIX); Windows maps SIGTERM to ``KeyboardInterrupt``."""
    task = asyncio.current_task()
    try:
        if task is not None:
            asyncio.get_running_loop().add_signal_handler(signal.SIGTERM, task.cancel)
    except NotImplementedError:
        signal.signal(signal.SIGTERM, signal.default_int_handler)

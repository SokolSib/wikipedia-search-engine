"""``python -m wse_indexer`` — one indexer run (one-shot container in docker compose).

Exit codes: 0 — new index built and the alias switched (a failed cleanup of old versions is only a warning);
1 — the run failed before the switch (PostgreSQL or Elasticsearch unreachable, another run in progress, documents
failed, nothing to index, alias name taken by an index): the alias still points at the previous version and the
incomplete index is deleted — except when the alias switch itself failed: then the new index is kept, because the
request may have been applied (check ``GET _alias/wiki_pages``); 2 — configuration error; 130 — interrupted
(Ctrl+C / SIGTERM): the incomplete index is deleted.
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
from wse_indexer.host.settings import SERVICE_NAME, IndexerSettings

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

    try:
        report = run(index(settings))
    except IndexerError as exc:
        _log.error("indexing failed: %s", exc)
        return 1
    except psycopg.OperationalError:
        _log.exception("cannot reach PostgreSQL")
        return 1
    except KeyboardInterrupt, asyncio.CancelledError:
        _log.warning("interrupted: the alias still points at the previous index")
        return EXIT_INTERRUPTED
    print(json.dumps(report.summary(), ensure_ascii=False, indent=2))
    return 0


async def index(settings: IndexerSettings) -> IndexReport:
    _cancel_on_sigterm()
    async with build_container(settings) as container:
        return await container.indexer.run()


def _cancel_on_sigterm() -> None:
    """``docker stop`` sends SIGTERM: cancel the run task (POSIX); Windows maps SIGTERM to ``KeyboardInterrupt``."""
    task = asyncio.current_task()
    try:
        if task is not None:
            asyncio.get_running_loop().add_signal_handler(signal.SIGTERM, task.cancel)
    except NotImplementedError:
        signal.signal(signal.SIGTERM, signal.default_int_handler)

"""``python -m wse_crawler [--seed URL]`` — one crawl run (one-shot container in docker compose).

Exit codes: 0 — done (also when the page budget was already used: nothing to do); 1 — the run failed (database
unreachable, robots.txt unavailable, bad seed, unexpected error); 2 — configuration or argument error;
130 — interrupted (Ctrl+C / SIGTERM): stored pages stay, the next run resumes.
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

from wse_crawler.domain.errors import CrawlError
from wse_crawler.domain.report import CrawlReport
from wse_crawler.host.container import build_container
from wse_crawler.host.settings import SERVICE_NAME, CrawlerSettings

_log = logging.getLogger("wse_crawler")
EXIT_INTERRUPTED = 130


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m wse_crawler", description="Crawl Wikipedia into PostgreSQL")
    parser.add_argument("--seed", help="start URL (default: crawl.seed_url from config)")
    args = parser.parse_args(argv)

    try:
        loaded = load_settings(SERVICE_NAME, CrawlerSettings)
    except ConfigError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    settings = loaded.settings
    configure_logging(settings.logging)
    log_snapshot(_log, loaded)

    # ``except*``: a worker's error leaves the crawler's TaskGroup wrapped in an ExceptionGroup, a plain
    # ``except CrawlError`` would never match it. ``except*`` matches both the bare and the grouped error.
    # ``return`` is not allowed inside ``except*``, hence the exit code variable.
    exit_code: int | None = None
    try:
        report = run(crawl(settings, args.seed or settings.crawl.seed_url))
    except* CrawlError as failed:
        _log.error("crawl failed: %s", "; ".join(str(exc) for exc in failed.exceptions))
        exit_code = 1
    except* psycopg.OperationalError as failed:
        _log.error("cannot reach PostgreSQL", exc_info=failed.exceptions[0])
        exit_code = 1
    except* KeyboardInterrupt, asyncio.CancelledError:
        _log.warning("interrupted: stored pages are kept, run again to resume")
        exit_code = EXIT_INTERRUPTED  # wins over an error raised at the same time: the run was stopped on purpose
    if exit_code is not None:
        return exit_code
    print(json.dumps(report.summary(), ensure_ascii=False, indent=2))
    return 0


async def crawl(settings: CrawlerSettings, seed: str) -> CrawlReport:
    _cancel_on_sigterm()
    async with build_container(settings) as container:
        return await container.crawler.crawl(seed)


def _cancel_on_sigterm() -> None:
    """``docker stop`` sends SIGTERM: cancel the crawl task so the TaskGroup, the HTTP client and the pool close cleanly.

    POSIX: a loop signal handler cancels the main task. Windows has no loop signal handlers: SIGTERM is mapped to
    ``KeyboardInterrupt`` (same path as Ctrl+C).
    """
    task = asyncio.current_task()
    try:
        if task is not None:
            asyncio.get_running_loop().add_signal_handler(signal.SIGTERM, task.cancel)
    except NotImplementedError:
        signal.signal(signal.SIGTERM, signal.default_int_handler)

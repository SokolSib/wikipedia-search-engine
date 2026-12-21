"""``python -m wse_search_api`` — runs the HTTP server (uvicorn, one process; long-lived container in compose).

Exit codes: 0 — stopped by Ctrl+C (SIGINT) after a graceful shutdown (in-flight requests get
``server.graceful_shutdown_s``); 1 — the start failed (Elasticsearch unreachable at warmup, port busy); 2 — configuration
error. SIGTERM (``docker stop``) also shuts down gracefully, then uvicorn re-raises the signal, so the process ends with
the conventional 143.
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import sys
from collections.abc import Sequence
from importlib.metadata import version

import uvicorn
from wse_common.logging import configure_logging
from wse_settings import ConfigError, load_settings, log_snapshot

from wse_search_api.api.application import create_api
from wse_search_api.host.container import build_search_service
from wse_search_api.host.settings import SERVICE_NAME, SearchApiSettings

_log = logging.getLogger("wse_search_api")


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m wse_search_api", description="BM25 search API over wiki_pages")
    parser.parse_args(argv)

    try:
        loaded = load_settings(SERVICE_NAME, SearchApiSettings)
    except ConfigError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    settings = loaded.settings
    configure_logging(settings.logging)
    log_snapshot(_log, loaded)

    app = create_api(lambda: build_search_service(settings), version=version("wse-search-api"))
    config = uvicorn.Config(
        app,
        host=settings.server.host,
        port=settings.server.port,
        log_config=None,  # keep our JSON logging (wse_common.logging); uvicorn loggers propagate to the root
        access_log=False,  # every search is logged by the service with timings
        timeout_graceful_shutdown=settings.server.graceful_shutdown_s,
        server_header=False,
    )
    server = uvicorn.Server(config)
    try:
        asyncio.run(server.serve())
    except SystemExit as exc:  # uvicorn calls sys.exit(3) when the lifespan startup (warmup) fails
        if exc.code in {0, None}:
            return 0
        _log.error("search-api did not start (see the errors above)")
        return 1
    except KeyboardInterrupt:  # uvicorn re-raises the captured SIGINT after the graceful shutdown
        return 0
    if not server.started:  # e.g. the port is busy: uvicorn logs it and returns
        _log.error("search-api did not start (see the errors above)")
        return 1
    return 0

"""``python -m wse_search_api`` — запускает HTTP-сервер (uvicorn, один процесс; долгоживущий контейнер в compose).

Коды выхода: 0 — остановлен по Ctrl+C (SIGINT) после graceful shutdown (запросам в работе даётся
``server.graceful_shutdown_s``); 1 — старт не удался (Elasticsearch недоступен на warmup, порт занят); 2 — ошибка
конфигурации. SIGTERM (``docker stop``) тоже завершает работу штатно, затем uvicorn пробрасывает сигнал заново,
так что процесс завершается с привычным кодом 143.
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
from wse_search_api.host.container import build_services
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

    app = create_api(lambda: build_services(settings), version=version("wse-search-api"))
    config = uvicorn.Config(
        app,
        host=settings.server.host,
        port=settings.server.port,
        log_config=None,  # сохраняем наше JSON-логирование (wse_common.logging); логгеры uvicorn уходят в root
        access_log=False,  # каждый поиск логирует сам сервис, с таймингами
        timeout_graceful_shutdown=settings.server.graceful_shutdown_s,
        server_header=False,
    )
    server = uvicorn.Server(config)
    try:
        asyncio.run(server.serve())
    except SystemExit as exc:  # uvicorn вызывает sys.exit(3), когда падает старт lifespan (warmup)
        if exc.code in {0, None}:
            return 0
        _log.error("search-api did not start (see the errors above)")
        return 1
    except KeyboardInterrupt:  # uvicorn заново поднимает перехваченный SIGINT после graceful shutdown
        return 0
    if not server.started:  # например, порт занят: uvicorn логирует это и возвращает управление
        _log.error("search-api did not start (see the errors above)")
        return 1
    return 0

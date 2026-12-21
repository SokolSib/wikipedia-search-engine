"""``python -m wse_crawler [--seed URL]`` — один запуск обхода (one-shot контейнер в docker compose).

Коды выхода: 0 — готово (и когда бюджет страниц уже исчерпан: делать нечего); 1 — запуск упал (БД
недоступна, robots.txt недоступен, плохой seed, непредвиденная ошибка); 2 — ошибка конфигурации или аргумента;
130 — прерван (Ctrl+C / SIGTERM): сохранённые страницы остаются, следующий запуск продолжит.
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

    # ``except*``: ошибка воркера выходит из TaskGroup crawler обёрнутой в ExceptionGroup, и обычный
    # ``except CrawlError`` её никогда не поймает. ``except*`` ловит и голую, и сгруппированную ошибку.
    # ``return`` внутри ``except*`` запрещён, отсюда переменная с кодом выхода.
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
        exit_code = EXIT_INTERRUPTED  # важнее ошибки, возникшей одновременно: запуск остановили намеренно
    if exit_code is not None:
        return exit_code
    print(json.dumps(report.summary(), ensure_ascii=False, indent=2))
    return 0


async def crawl(settings: CrawlerSettings, seed: str) -> CrawlReport:
    _cancel_on_sigterm()
    async with build_container(settings) as container:
        return await container.crawler.crawl(seed)


def _cancel_on_sigterm() -> None:
    """``docker stop`` шлёт SIGTERM: отменить задачу обхода, чтобы TaskGroup, HTTP-клиент и пул закрылись чисто.

    POSIX: обработчик сигнала в loop отменяет главную задачу. На Windows обработчиков сигналов в loop нет: SIGTERM
    отображается в ``KeyboardInterrupt`` (тот же путь, что и Ctrl+C).
    """
    task = asyncio.current_task()
    try:
        if task is not None:
            asyncio.get_running_loop().add_signal_handler(signal.SIGTERM, task.cancel)
    except NotImplementedError:
        signal.signal(signal.SIGTERM, signal.default_int_handler)

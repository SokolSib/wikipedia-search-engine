"""``python -m wse_indexer`` — один прогон индексатора (одноразовый контейнер в docker compose).

Коды выхода:
0 — новый индекс построен и alias переключён (неудачная очистка старых версий — только warning); JSON-отчёт в stdout.
1 — прогон упал (PostgreSQL или Elasticsearch недоступен, embedding-service не стал готов вовремя, вектор не получен
    или не того размера, идёт другой прогон, документы не проиндексировались, нечего
    индексировать, имя alias занято индексом, переключение отклонено): alias по-прежнему указывает на предыдущую
    версию, новый индекс удалён. Исключение: запрос ``_aliases`` не получил ответа или получил 5xx — исход
    неизвестен, новый индекс сохраняется; проверьте ``GET _alias/<alias>``.
2 — ошибка конфигурации.
130 — прерван (Ctrl+C / SIGTERM): до переключения новый индекс удаляется; в логе сказано, переключился ли alias
      (прерван, пока запрос ``_aliases`` был в полёте: исход неизвестен, проверьте ``GET _alias/<alias>``).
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
        elif report.switch_sent:  # запрос мог быть применён: новый индекс сохраняется
            _log.warning("interrupted during the alias switch: outcome unknown, check GET _alias/%s", report.alias)
        else:
            _log.warning("interrupted: the alias still points at the previous index")
        return EXIT_INTERRUPTED
    print(json.dumps(report.summary(), ensure_ascii=False, indent=2))
    return 0


async def index(settings: IndexerSettings, report: IndexReport) -> None:
    """Заполняет ``report`` на месте, чтобы и прерванный прогон мог сказать, переключён ли alias."""
    _cancel_on_sigterm()
    async with build_container(settings) as container:
        await container.indexer.run(report)


def _cancel_on_sigterm() -> None:
    """``docker stop`` шлёт SIGTERM: отменяем задачу прогона (POSIX); на Windows SIGTERM — ``KeyboardInterrupt``."""
    task = asyncio.current_task()
    try:
        if task is not None:
            asyncio.get_running_loop().add_signal_handler(signal.SIGTERM, task.cancel)
    except NotImplementedError:
        signal.signal(signal.SIGTERM, signal.default_int_handler)

"""gRPC-сервер (``grpc.aio``): Embed + стандартный health, лимиты сообщений, graceful shutdown.

Остановка: SIGTERM (``docker stop``, POSIX) или Ctrl+C -> health NOT_SERVING -> ``server.stop(grace)``: новые вызовы
отклоняются, незавершённым даётся ``server.graceful_shutdown_s``. Обработчик SIGTERM ставится до загрузки модели
(``terminate_event``): в контейнере процесс — PID 1, а PID 1 без обработчика игнорирует SIGTERM.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import signal
from dataclasses import dataclass

import grpc

from wse_embedding_service.api.grpc.health import Health
from wse_embedding_service.api.grpc.servicer import EmbeddingServicer, embedding_handler
from wse_embedding_service.business.abstractions import TextEmbedder
from wse_embedding_service.host.settings import ServerSection

_log = logging.getLogger(__name__)
_MB = 1024 * 1024


class StartError(Exception):
    """Сервер не смог стартовать (порт занят или адрес некорректен)."""


@dataclass(slots=True)
class RunningServer:
    server: grpc.aio.Server
    health: Health
    port: int

    async def stop(self, grace_s: float) -> None:
        await self.health.shutting_down()
        await self.server.stop(grace_s)


async def start_server(embedder: TextEmbedder, settings: ServerSection) -> RunningServer:
    """Биндит и запускает; порт 0 выбирает свободный (тесты). Health переходит в SERVING, когда сервер запущен."""
    limit = settings.grpc_max_message_mb * _MB
    server = grpc.aio.server(
        maximum_concurrent_rpcs=settings.max_concurrent_rpcs,
        options=[
            ("grpc.max_receive_message_length", limit),
            ("grpc.max_send_message_length", limit),
            # Linux: gRPC по умолчанию ставит SO_REUSEPORT, и второй сервер молча разделил бы занятый порт.
            ("grpc.so_reuseport", 0),
        ],
    )
    server.add_generic_rpc_handlers((embedding_handler(EmbeddingServicer(embedder)),))
    health = Health()
    health.register(server)
    address = f"{settings.host}:{settings.port}"
    try:
        port = server.add_insecure_port(address)
    except RuntimeError as exc:  # grpc бросает исключение, если не может сделать bind
        raise StartError(f"cannot listen on {address}: {exc}") from exc
    if port == 0:
        raise StartError(f"cannot listen on {address}")
    await server.start()
    await health.serving()
    _log.info("embedding-service listening", extra={"address": f"{settings.host}:{port}", "dims": embedder.dims})
    return RunningServer(server, health, port)


def terminate_event() -> asyncio.Event:
    """Event, который выставляет SIGTERM (POSIX; на Windows вместо этого Ctrl+C отменяет задачу)."""
    stop = asyncio.Event()
    with contextlib.suppress(NotImplementedError):
        asyncio.get_running_loop().add_signal_handler(signal.SIGTERM, stop.set)
    return stop


async def serve(embedder: TextEmbedder, settings: ServerSection, stop: asyncio.Event) -> None:
    if stop.is_set():  # SIGTERM пришёл во время загрузки модели: порт вообще не открываем
        _log.info("embedding-service stopped before it started")
        return
    running = await start_server(embedder, settings)
    try:
        await stop.wait()
    finally:  # и при Ctrl+C: asyncio.run отменяет эту задачу, остановка всё равно выполняется
        _log.info("embedding-service stopping", extra={"grace_s": settings.graceful_shutdown_s})
        await running.stop(settings.graceful_shutdown_s)

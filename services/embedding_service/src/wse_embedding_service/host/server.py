"""The gRPC server (``grpc.aio``): Embed + standard health, message limits, graceful shutdown.

Shutdown: SIGTERM (``docker stop``, POSIX) or Ctrl+C -> health NOT_SERVING -> ``server.stop(grace)``: new calls are
rejected, in-flight ones get ``server.graceful_shutdown_s``. The SIGTERM handler is installed before the model load
(``terminate_event``): the process is PID 1 in the container, and PID 1 ignores SIGTERM without a handler.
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
    """The server could not start (the port is busy or the address is invalid)."""


@dataclass(slots=True)
class RunningServer:
    server: grpc.aio.Server
    health: Health
    port: int

    async def stop(self, grace_s: float) -> None:
        await self.health.shutting_down()
        await self.server.stop(grace_s)


async def start_server(embedder: TextEmbedder, settings: ServerSection) -> RunningServer:
    """Binds and starts; the port 0 picks a free one (tests). Health turns SERVING once the server runs."""
    limit = settings.grpc_max_message_mb * _MB
    server = grpc.aio.server(
        maximum_concurrent_rpcs=settings.max_concurrent_rpcs,
        options=[
            ("grpc.max_receive_message_length", limit),
            ("grpc.max_send_message_length", limit),
            # Linux: gRPC sets SO_REUSEPORT by default, and a second server would silently share the busy port.
            ("grpc.so_reuseport", 0),
        ],
    )
    server.add_generic_rpc_handlers((embedding_handler(EmbeddingServicer(embedder)),))
    health = Health()
    health.register(server)
    address = f"{settings.host}:{settings.port}"
    try:
        port = server.add_insecure_port(address)
    except RuntimeError as exc:  # grpc raises when it cannot bind
        raise StartError(f"cannot listen on {address}: {exc}") from exc
    if port == 0:
        raise StartError(f"cannot listen on {address}")
    await server.start()
    await health.serving()
    _log.info("embedding-service listening", extra={"address": f"{settings.host}:{port}", "dims": embedder.dims})
    return RunningServer(server, health, port)


def terminate_event() -> asyncio.Event:
    """An event set by SIGTERM (POSIX; on Windows Ctrl+C cancels the task instead)."""
    stop = asyncio.Event()
    with contextlib.suppress(NotImplementedError):
        asyncio.get_running_loop().add_signal_handler(signal.SIGTERM, stop.set)
    return stop


async def serve(embedder: TextEmbedder, settings: ServerSection, stop: asyncio.Event) -> None:
    if stop.is_set():  # SIGTERM came during the model load: do not open the port at all
        _log.info("embedding-service stopped before it started")
        return
    running = await start_server(embedder, settings)
    try:
        await stop.wait()
    finally:  # also on Ctrl+C: asyncio.run cancels this task, the shutdown still runs
        _log.info("embedding-service stopping", extra={"grace_s": settings.graceful_shutdown_s})
        await running.stop(settings.graceful_shutdown_s)

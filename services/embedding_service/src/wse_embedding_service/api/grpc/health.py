"""Standard gRPC health checking (``grpc.health.v1.Health``, package ``grpcio-health-checking``).

Statuses are kept for the whole server (``""``) and for ``embedding.EmbeddingService``. The library servicer starts
with ``""`` = SERVING; the server sets both explicitly once the model is loaded and warmed up, and
``enter_graceful_shutdown`` turns them NOT_SERVING before the server stops. ``server.stop`` follows at once and
rejects new calls (health ``Check`` too), so only open ``Watch`` streams see NOT_SERVING; a ``Check`` gets UNAVAILABLE.
"""

from __future__ import annotations

from typing import Any, cast

import grpc
from grpc_health.v1 import health, health_pb2, health_pb2_grpc  # no type stubs: wrapped here
from wse_contracts.embedding import SERVICE_NAME

SERVICES = ("", SERVICE_NAME)


class Health:
    def __init__(self) -> None:
        self._servicer: Any = health.aio.HealthServicer()

    def register(self, server: grpc.aio.Server) -> None:
        health_pb2_grpc.add_HealthServicer_to_server(self._servicer, server)

    async def serving(self) -> None:
        for service in SERVICES:
            await self._servicer.set(service, health_pb2.HealthCheckResponse.SERVING)

    async def shutting_down(self) -> None:
        await self._servicer.enter_graceful_shutdown()


async def check(channel: grpc.aio.Channel, service: str = "", timeout_s: float = 2.0) -> bool:
    """Client side (``python -m wse_embedding_service health``, docker HEALTHCHECK): ``True`` when SERVING."""
    stub: Any = health_pb2_grpc.HealthStub(channel)
    response = await stub.Check(health_pb2.HealthCheckRequest(service=service), timeout=timeout_s)
    status = cast(int, response.status)
    return status == cast(int, health_pb2.HealthCheckResponse.SERVING)

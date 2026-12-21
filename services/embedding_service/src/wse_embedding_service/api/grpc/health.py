"""Стандартный gRPC health checking (``grpc.health.v1.Health``, пакет ``grpcio-health-checking``).

Статусы хранятся для всего сервера (``""``) и для ``embedding.EmbeddingService``. Servicer библиотеки стартует
с ``""`` = SERVING; сервер явно выставляет оба, когда модель загружена и прогрета, а ``enter_graceful_shutdown``
переводит их в NOT_SERVING до остановки сервера. Сразу за ним идёт ``server.stop``, он отклоняет новые вызовы
(и health ``Check`` тоже), поэтому NOT_SERVING видят только открытые стримы ``Watch``; ``Check`` получает UNAVAILABLE.
"""

from __future__ import annotations

from typing import Any, cast

import grpc
from grpc_health.v1 import health, health_pb2, health_pb2_grpc  # нет type stubs: обёрнуто здесь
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
    """Клиентская сторона (``python -m wse_embedding_service health``, docker HEALTHCHECK): ``True`` при SERVING."""
    stub: Any = health_pb2_grpc.HealthStub(channel)
    response = await stub.Check(health_pb2.HealthCheckRequest(service=service), timeout=timeout_s)
    status = cast(int, response.status)
    return status == cast(int, health_pb2.HealthCheckResponse.SERVING)

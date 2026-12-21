"""``EmbeddingClient`` индексатора: общий клиент из ``wse_contracts.embedding.client`` (D-go5-4 B), чьи ошибки
переведены в доменные ошибки индексатора, поэтому ``business`` никогда не видит gRPC.

Канал создаётся один раз в ``host`` (``open_channel``). У каждого вызова есть deadline (``embedding.timeout_s``);
retry между сервисами нет (architecture.md §4 integration): упавший вызов валит прогон, а повторный запуск
идемпотентен.
"""

from __future__ import annotations

from collections.abc import Sequence

import grpc
from wse_contracts.embedding.client import (
    EmbeddingServiceClient,
    EmbeddingServiceRejectedError,
    EmbeddingServiceUnavailableError,
)

from wse_indexer.domain.errors import EmbeddingError, EmbeddingUnavailableError


class GrpcEmbeddingClient:
    def __init__(self, channel: grpc.aio.Channel, *, address: str, timeout_s: float) -> None:
        self._client = EmbeddingServiceClient(channel, address=address, timeout_s=timeout_s)

    async def wait_ready(self, timeout_s: float) -> None:
        try:
            await self._client.wait_ready(timeout_s)
        except EmbeddingServiceUnavailableError as exc:
            raise EmbeddingUnavailableError(str(exc)) from exc

    async def embed(self, text: str) -> Sequence[float]:
        try:
            return await self._client.embed(text)
        except EmbeddingServiceUnavailableError as exc:  # недоступен, перегружен, deadline истёк
            raise EmbeddingUnavailableError(str(exc)) from exc
        except EmbeddingServiceRejectedError as exc:  # сервис ответил ошибкой
            raise EmbeddingError(str(exc)) from exc

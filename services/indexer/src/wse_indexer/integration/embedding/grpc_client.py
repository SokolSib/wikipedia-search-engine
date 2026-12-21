"""``EmbeddingClient`` over gRPC: ``embedding.EmbeddingService/Embed`` of ``proto/embedding.proto`` (``wse_contracts``).

The channel is created once in ``host`` (one HTTP/2 connection, reused by all calls). Every call has a deadline
(``embedding.timeout_s``); there are no retries between services (architecture.md §4 integration): a failed call fails
the run, and a rerun is idempotent. Waiting for the service at start is not a retry: embedding-service opens its port
only after the model is loaded and warmed up, so "the channel is READY" means "vectors can be computed".
"""

from __future__ import annotations

import asyncio
from collections.abc import Sequence

import grpc
from wse_contracts.embedding import EMBED_METHOD, EmbedRequest, EmbedResponse

from wse_indexer.domain.errors import EmbeddingError, EmbeddingUnavailableError

_UNAVAILABLE = frozenset({grpc.StatusCode.UNAVAILABLE, grpc.StatusCode.DEADLINE_EXCEEDED, grpc.StatusCode.CANCELLED})


class GrpcEmbeddingClient:
    def __init__(self, channel: grpc.aio.Channel, *, address: str, timeout_s: float) -> None:
        self._channel = channel
        self._address = address
        self._timeout_s = timeout_s
        self._embed = channel.unary_unary(
            EMBED_METHOD,
            request_serializer=EmbedRequest.SerializeToString,
            response_deserializer=EmbedResponse.FromString,
        )

    async def wait_ready(self, timeout_s: float) -> None:
        try:
            await asyncio.wait_for(self._channel.channel_ready(), timeout=timeout_s)
        except TimeoutError as exc:
            raise EmbeddingUnavailableError(
                f"embedding-service at {self._address} is not ready after {timeout_s:g} s"
            ) from exc

    async def embed(self, text: str) -> Sequence[float]:
        try:
            response: EmbedResponse = await self._embed(EmbedRequest(text=text), timeout=self._timeout_s)
        except grpc.aio.AioRpcError as exc:
            message = f"embedding-service at {self._address}: {exc.code().name}: {exc.details()}"
            if exc.code() in _UNAVAILABLE:
                raise EmbeddingUnavailableError(message) from exc
            raise EmbeddingError(message) from exc
        return response.vector

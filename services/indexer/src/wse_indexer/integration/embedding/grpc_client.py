"""``EmbeddingClient`` of the indexer: the shared client of ``wse_contracts.embedding.client`` (D-go5-4 B) with its
errors translated into the indexer's domain errors, so ``business`` never sees gRPC.

The channel is created once in ``host`` (``open_channel``). Every call has a deadline (``embedding.timeout_s``); there
are no retries between services (architecture.md §4 integration): a failed call fails the run, and a rerun is
idempotent.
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
        except EmbeddingServiceUnavailableError as exc:  # unreachable, overloaded, deadline exceeded
            raise EmbeddingUnavailableError(str(exc)) from exc
        except EmbeddingServiceRejectedError as exc:  # the service answered with an error
            raise EmbeddingError(str(exc)) from exc

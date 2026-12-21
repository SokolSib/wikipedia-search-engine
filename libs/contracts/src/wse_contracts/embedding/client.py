"""Client of ``embedding.EmbeddingService/Embed`` shared by indexer and search-api (owner decision D-go5-4 B).

The team keeps a service's client next to its contract (``md-<domain>-shared`` ApiClient, architecture.md §2): one
place for the deadline, the status codes and the channel options. Callers translate the errors below into their own
domain errors in their ``integration`` layer, so their business code never sees gRPC.

No retries between services (architecture.md §4 integration): every call has a deadline and fails once.
embedding-service opens its port only after loading and warming up the model, so "the channel is READY" means
"vectors can be computed".
"""

from __future__ import annotations

import asyncio

import grpc

from wse_contracts.embedding import EMBED_METHOD, EmbedRequest, EmbedResponse

_MB = 1024 * 1024
# The service is reachable but cannot answer now: the caller may try later (503/504), the request itself is fine.
# RESOURCE_EXHAUSTED is also what the client's own message limits raise (answer or request over max_*_message_length).
# A 384-float answer is ~2 KB and the callers cap the text (indexer embedding.max_chars, search-api query.max_len)
# against the 4 MB limit, so here it means the server's max_concurrent_rpcs (overload); lifting those caps would
# turn a permanent error into a "try later" one.
_UNAVAILABLE = frozenset({grpc.StatusCode.UNAVAILABLE, grpc.StatusCode.CANCELLED, grpc.StatusCode.RESOURCE_EXHAUSTED})


class EmbeddingServiceError(Exception):
    """Base class: no vector for this text."""


class EmbeddingServiceUnavailableError(EmbeddingServiceError):
    """Nobody listens, the service is not ready in time, overloaded, or the call was cancelled."""


class EmbeddingServiceTimeoutError(EmbeddingServiceUnavailableError):
    """No answer within the deadline of the call."""


class EmbeddingServiceRejectedError(EmbeddingServiceError):
    """The service answered with an error: the text is invalid (``INVALID_ARGUMENT``) or it failed (``INTERNAL``)."""


def open_channel(address: str, *, max_message_mb: int) -> grpc.aio.Channel:
    """One channel per process (one HTTP/2 connection reused by all calls); the caller closes it."""
    limit = max_message_mb * _MB
    return grpc.aio.insecure_channel(
        address,
        options=[
            ("grpc.max_receive_message_length", limit),
            ("grpc.max_send_message_length", limit),
            # While the service loads its model, reconnects back off (default 1 s x1.6 up to 120 s) and wait_ready
            # could miss a service that is already up: retry at least every 5 s.
            ("grpc.initial_reconnect_backoff_ms", 1000),
            ("grpc.max_reconnect_backoff_ms", 5000),
        ],
    )


class EmbeddingServiceClient:
    def __init__(self, channel: grpc.aio.Channel, *, address: str, timeout_s: float) -> None:
        self._channel = channel
        self._address = address
        self._timeout_s = timeout_s
        self._embed = channel.unary_unary(
            EMBED_METHOD,
            request_serializer=EmbedRequest.SerializeToString,
            response_deserializer=EmbedResponse.FromString,
        )

    @property
    def address(self) -> str:
        return self._address

    async def wait_ready(self, timeout_s: float) -> None:
        """Waits until the channel is READY; ``EmbeddingServiceUnavailableError`` after ``timeout_s``."""
        try:
            await asyncio.wait_for(self._channel.channel_ready(), timeout=timeout_s)
        except grpc.aio.UsageError as exc:  # the channel is closed: only while the caller shuts down
            raise EmbeddingServiceUnavailableError(f"embedding-service channel to {self._address} is closed") from exc
        except TimeoutError as exc:
            raise EmbeddingServiceUnavailableError(
                f"embedding-service at {self._address} is not ready after {timeout_s:g} s"
            ) from exc

    async def embed(self, text: str) -> list[float]:
        try:
            response: EmbedResponse = await self._embed(EmbedRequest(text=text), timeout=self._timeout_s)
        except grpc.aio.AioRpcError as exc:
            message = f"embedding-service at {self._address}: {exc.code().name}: {exc.details()}"
            if exc.code() is grpc.StatusCode.DEADLINE_EXCEEDED:
                raise EmbeddingServiceTimeoutError(message) from exc
            if exc.code() in _UNAVAILABLE:
                raise EmbeddingServiceUnavailableError(message) from exc
            raise EmbeddingServiceRejectedError(message) from exc
        except grpc.aio.UsageError as exc:  # not an RPC error: a request still running after the channel closed
            raise EmbeddingServiceUnavailableError(f"embedding-service channel to {self._address} is closed") from exc
        return list(response.vector)

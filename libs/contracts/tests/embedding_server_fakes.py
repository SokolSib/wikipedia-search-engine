"""Fake embedding-service for tests of every service that calls it (indexer, search-api) and of the shared client.

A plain module on the pytest ``pythonpath`` (``pyproject.toml``), like the per-service ``fakes`` modules.
"""

from __future__ import annotations

import asyncio
import hashlib
import threading
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager, contextmanager
from dataclasses import dataclass, field

import grpc
from wse_contracts.embedding import SERVICE_NAME, EmbedRequest, EmbedResponse
from wse_contracts.index_schema import EMBEDDING_DIMS


def fake_vector(text: str, dims: int = EMBEDDING_DIMS) -> tuple[float, ...]:
    """Deterministic vector of a text: the same text gives the same vector (idempotent reindex), another text (even a
    permutation of the same bytes) another vector. Values k/128 are exact in float32, so they survive ES unchanged."""
    digest = hashlib.sha256(text.encode()).digest()
    return tuple((digest[i % len(digest)] ^ (i & 0xFF)) / 128 - 1 for i in range(dims))


@dataclass
class EmbeddingServerBehaviour:
    """What the fake embedding-service does with the next calls."""

    dims: int = EMBEDDING_DIMS
    abort: grpc.StatusCode | None = None
    delay_s: float = 0.0
    texts: list[str] = field(default_factory=list)


@asynccontextmanager
async def fake_embedding_server(behaviour: EmbeddingServerBehaviour) -> AsyncIterator[str]:
    """In-process gRPC server with the contract of ``proto/embedding.proto`` (no model); yields ``host:port``."""

    async def embed(
        request: EmbedRequest, context: grpc.aio.ServicerContext[EmbedRequest, EmbedResponse]
    ) -> EmbedResponse:
        behaviour.texts.append(request.text)
        if behaviour.delay_s:
            await asyncio.sleep(behaviour.delay_s)
        if behaviour.abort is not None:
            await context.abort(behaviour.abort, "fake failure")
        return EmbedResponse(vector=fake_vector(request.text, behaviour.dims))

    server = grpc.aio.server()
    handler = grpc.unary_unary_rpc_method_handler(
        embed, request_deserializer=EmbedRequest.FromString, response_serializer=EmbedResponse.SerializeToString
    )
    server.add_generic_rpc_handlers((grpc.method_handlers_generic_handler(SERVICE_NAME, {"Embed": handler}),))
    port = server.add_insecure_port("127.0.0.1:0")
    await server.start()
    try:
        yield f"127.0.0.1:{port}"
    finally:
        await server.stop(0)


@contextmanager
def fake_embedding_server_in_thread(behaviour: EmbeddingServerBehaviour) -> Iterator[str]:
    """The same fake for synchronous tests (FastAPI ``TestClient`` runs the app on its own loop): the server runs on an
    event loop of a background thread; yields ``host:port``."""
    loop = asyncio.new_event_loop()
    thread = threading.Thread(target=loop.run_forever, name="fake-embedding-service", daemon=True)
    thread.start()
    server = fake_embedding_server(behaviour)
    try:
        entering = asyncio.run_coroutine_threadsafe(server.__aenter__(), loop)
        try:
            address = entering.result(timeout=10)
        except BaseException:
            entering.cancel()  # a slow start must not leave a bound port behind
            asyncio.run_coroutine_threadsafe(server.__aexit__(None, None, None), loop).result(timeout=10)
            raise
        try:
            yield address
        finally:
            asyncio.run_coroutine_threadsafe(server.__aexit__(None, None, None), loop).result(timeout=10)
    finally:
        loop.call_soon_threadsafe(loop.stop)
        thread.join(timeout=10)
        if not thread.is_alive():  # closing a running loop would replace the real error with a RuntimeError
            loop.close()

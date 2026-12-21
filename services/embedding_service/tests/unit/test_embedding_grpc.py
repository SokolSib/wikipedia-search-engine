"""gRPC API in process (no model): the contract of the assignment, status codes, health, limits, graceful stop."""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Any

import grpc
import pytest
from embedding_fakes import FakeEmbedder, fake_vector
from grpc_health.v1 import health_pb2, health_pb2_grpc
from wse_contracts.embedding import EMBED_METHOD, SERVICE_NAME, EmbedRequest, EmbedResponse
from wse_contracts.embedding.embedding_pb2_grpc import EmbeddingServiceStub
from wse_embedding_service.api.grpc.health import check
from wse_embedding_service.domain.errors import InferenceError, InvalidTextError
from wse_embedding_service.host.server import RunningServer, StartError, start_server
from wse_embedding_service.host.settings import ServerSection


def server_section(**changes: Any) -> ServerSection:
    values: dict[str, Any] = {
        "host": "127.0.0.1",
        "port": 0,  # a free port
        "inference_workers": 1,
        "max_text_chars": 100,
        "grpc_max_message_mb": 1,
        "warmup_on_start": False,
        "graceful_shutdown_s": 0.5,
    }
    return ServerSection.model_construct(**(values | changes))  # port 0 (a free port) is valid only in tests


@pytest.fixture
async def embedder() -> FakeEmbedder:
    return FakeEmbedder()


@pytest.fixture
async def running(embedder: FakeEmbedder) -> AsyncIterator[RunningServer]:
    server = await start_server(embedder, server_section())
    yield server
    await server.stop(0)


@pytest.fixture
async def channel(running: RunningServer) -> AsyncIterator[grpc.aio.Channel]:
    async with grpc.aio.insecure_channel(f"127.0.0.1:{running.port}") as channel:
        yield channel


def embed_call(channel: grpc.aio.Channel) -> grpc.aio.UnaryUnaryMultiCallable[EmbedRequest, EmbedResponse]:
    return channel.unary_unary(
        EMBED_METHOD, request_serializer=EmbedRequest.SerializeToString, response_deserializer=EmbedResponse.FromString
    )


async def test_embed_answers_a_384_vector_over_the_assignment_contract(channel: grpc.aio.Channel) -> None:
    response = await embed_call(channel)(EmbedRequest(text="Elasticsearch is a search engine"), timeout=5)

    assert len(response.vector) == 384
    assert list(response.vector) == pytest.approx(fake_vector("Elasticsearch is a search engine"), abs=1e-6)


async def test_the_generated_stub_reaches_the_same_method(channel: grpc.aio.Channel) -> None:
    stub = EmbeddingServiceStub(channel)  # type: ignore[no-untyped-call]  # generated, untyped; what any other client of embedding.proto would use

    response = await stub.Embed(EmbedRequest(text="Lucene"), timeout=5)

    assert len(response.vector) == 384


@pytest.mark.parametrize(
    ("error", "code", "details"),
    [
        (InvalidTextError("text is empty"), grpc.StatusCode.INVALID_ARGUMENT, "text is empty"),
        (InferenceError("torch: out of memory"), grpc.StatusCode.INTERNAL, "inference failed"),  # no internals out
    ],
)
async def test_errors_become_status_codes(
    channel: grpc.aio.Channel, embedder: FakeEmbedder, error: Exception, code: grpc.StatusCode, details: str
) -> None:
    embedder.error = error

    with pytest.raises(grpc.aio.AioRpcError) as caught:
        await embed_call(channel)(EmbedRequest(text="x"), timeout=5)

    assert (caught.value.code(), caught.value.details()) == (code, details)


async def test_message_over_the_limit_is_rejected_by_grpc(channel: grpc.aio.Channel) -> None:
    with pytest.raises(grpc.aio.AioRpcError) as caught:
        await embed_call(channel)(EmbedRequest(text="x" * (1024 * 1024 + 1)), timeout=5)

    assert caught.value.code() == grpc.StatusCode.RESOURCE_EXHAUSTED


async def test_health_is_serving_for_the_server_and_the_service(channel: grpc.aio.Channel) -> None:
    assert await check(channel)
    assert await check(channel, SERVICE_NAME)


async def test_stop_turns_health_not_serving_first(running: RunningServer, channel: grpc.aio.Channel) -> None:
    await running.health.shutting_down()  # the first step of RunningServer.stop

    stub = health_pb2_grpc.HealthStub(channel)
    response = await stub.Check(health_pb2.HealthCheckRequest(service=SERVICE_NAME), timeout=5)
    assert response.status == health_pb2.HealthCheckResponse.NOT_SERVING
    assert not await check(channel)


async def test_busy_port_fails_the_start(running: RunningServer, embedder: FakeEmbedder) -> None:
    with pytest.raises(StartError, match="cannot listen"):
        await start_server(embedder, server_section(port=running.port))

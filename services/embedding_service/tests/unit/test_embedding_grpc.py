"""gRPC API в процессе (без модели): контракт задания, коды статусов, health, лимиты, graceful stop."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from typing import Any

import grpc
import pytest
from embedding_fakes import FakeEmbedder, FakeModel, fake_vector
from grpc_health.v1 import health_pb2, health_pb2_grpc
from wse_contracts.embedding import EMBED_METHOD, SERVICE_NAME, EmbedRequest, EmbedResponse
from wse_contracts.embedding.embedding_pb2_grpc import EmbeddingServiceStub
from wse_embedding_service.api.grpc.health import check
from wse_embedding_service.business.embed.embedding_service import EmbeddingService
from wse_embedding_service.domain.embedding import TextLimits
from wse_embedding_service.domain.errors import InferenceError, InvalidTextError
from wse_embedding_service.host.server import RunningServer, StartError, serve, start_server
from wse_embedding_service.host.settings import ServerSection


def server_section(**changes: Any) -> ServerSection:
    values: dict[str, Any] = {
        "host": "127.0.0.1",
        "port": 0,  # свободный порт
        "inference_workers": 1,
        "max_concurrent_rpcs": 64,
        "max_text_chars": 100,
        "grpc_max_message_mb": 1,
        "warmup_on_start": False,
        "graceful_shutdown_s": 0.5,
    }
    return ServerSection.model_construct(**(values | changes))  # порт 0 (свободный порт) допустим только в тестах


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
    stub = EmbeddingServiceStub(channel)  # type: ignore[no-untyped-call]  # сгенерированный, без типов; им пользовался бы любой другой клиент embedding.proto

    response = await stub.Embed(EmbedRequest(text="Lucene"), timeout=5)

    assert len(response.vector) == 384


@pytest.mark.parametrize(
    ("error", "code", "details"),
    [
        (InvalidTextError("text is empty"), grpc.StatusCode.INVALID_ARGUMENT, "text is empty"),
        (InferenceError("torch: out of memory"), grpc.StatusCode.INTERNAL, "inference failed"),  # без деталей наружу
        (RuntimeError("secret path /app/x"), grpc.StatusCode.INTERNAL, "internal error"),  # баг: тоже без деталей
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


async def test_stop_turns_health_not_serving_before_the_server_stops(embedder: FakeEmbedder) -> None:
    running = await start_server(embedder, server_section())
    async with grpc.aio.insecure_channel(f"127.0.0.1:{running.port}") as channel:
        watch = health_pb2_grpc.HealthStub(channel).Watch(health_pb2.HealthCheckRequest(service=SERVICE_NAME))
        first = await watch.read()
        stopping = asyncio.create_task(running.stop(0.5))  # сам RunningServer.stop, а не его части
        second = await asyncio.wait_for(watch.read(), timeout=5)
        await stopping
    serving = health_pb2.HealthCheckResponse
    assert (first.status, second.status) == (serving.SERVING, serving.NOT_SERVING)


async def test_too_long_text_is_invalid_argument_over_grpc(embedder: FakeEmbedder) -> None:
    running = await start_server(EmbeddingService(FakeModel(), TextLimits(max_chars=10)), server_section())
    try:
        async with grpc.aio.insecure_channel(f"127.0.0.1:{running.port}") as channel:
            with pytest.raises(grpc.aio.AioRpcError) as caught:
                await embed_call(channel)(EmbedRequest(text="x" * 11), timeout=5)
    finally:
        await running.stop(0)
    assert caught.value.code() == grpc.StatusCode.INVALID_ARGUMENT


async def test_sigterm_during_the_model_load_does_not_open_the_port(embedder: FakeEmbedder) -> None:
    stop = asyncio.Event()
    stop.set()  # то же делает обработчик SIGTERM, поставленный до загрузки

    await asyncio.wait_for(serve(embedder, server_section(), stop), timeout=5)  # возвращается сразу, без сервера


async def test_serve_runs_until_the_stop_event(embedder: FakeEmbedder) -> None:
    stop = asyncio.Event()
    serving = asyncio.create_task(serve(embedder, server_section(), stop))
    await asyncio.sleep(0.2)
    assert not serving.done()

    stop.set()
    await asyncio.wait_for(serving, timeout=5)


async def test_busy_port_fails_the_start(running: RunningServer, embedder: FakeEmbedder) -> None:
    with pytest.raises(StartError, match="cannot listen"):
        await start_server(embedder, server_section(port=running.port))

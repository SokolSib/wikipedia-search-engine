"""search-api adapter of the shared embedding client: contract errors -> domain errors, vector size, readiness."""

from __future__ import annotations

from collections.abc import AsyncIterator

import grpc
import pytest
from embedding_server_fakes import EmbeddingServerBehaviour, fake_embedding_server, fake_vector
from wse_contracts.embedding.client import EmbeddingServiceClient, open_channel
from wse_search_api.domain.errors import EmbeddingBackendError, EmbeddingTimeoutError, EmbeddingUnavailableError
from wse_search_api.integration.embedding.grpc_client import GrpcEmbeddingClient


@pytest.fixture
def behaviour() -> EmbeddingServerBehaviour:
    return EmbeddingServerBehaviour()


@pytest.fixture
async def embedder(behaviour: EmbeddingServerBehaviour) -> AsyncIterator[GrpcEmbeddingClient]:
    async with fake_embedding_server(behaviour) as address, open_channel(address, max_message_mb=4) as channel:
        client = EmbeddingServiceClient(channel, address=address, timeout_s=0.3)
        yield GrpcEmbeddingClient(client, dims=384, ready_timeout_s=2)


async def test_vector_of_the_query(embedder: GrpcEmbeddingClient, behaviour: EmbeddingServerBehaviour) -> None:
    assert await embedder.readiness() == "ok"
    assert list(await embedder.embed("how search engines work")) == pytest.approx(
        list(fake_vector("how search engines work"))
    )
    assert behaviour.texts == ["how search engines work"]


@pytest.mark.parametrize(
    ("code", "error"),
    [
        (grpc.StatusCode.UNAVAILABLE, EmbeddingUnavailableError),
        (grpc.StatusCode.RESOURCE_EXHAUSTED, EmbeddingUnavailableError),
        (grpc.StatusCode.INVALID_ARGUMENT, EmbeddingBackendError),
        (grpc.StatusCode.INTERNAL, EmbeddingBackendError),
    ],
)
async def test_status_codes_become_domain_errors_without_the_address(
    embedder: GrpcEmbeddingClient, behaviour: EmbeddingServerBehaviour, code: grpc.StatusCode, error: type[Exception]
) -> None:
    behaviour.abort = code

    with pytest.raises(error) as raised:
        await embedder.embed("x")
    assert "127.0.0.1" not in str(raised.value)  # the address goes to the log, not to the client


async def test_deadline_is_a_timeout(embedder: GrpcEmbeddingClient, behaviour: EmbeddingServerBehaviour) -> None:
    behaviour.delay_s = 1

    with pytest.raises(EmbeddingTimeoutError):
        await embedder.embed("x")
    assert len(behaviour.texts) == 1  # no retry


async def test_a_vector_of_another_size_is_a_broken_contract(
    embedder: GrpcEmbeddingClient, behaviour: EmbeddingServerBehaviour
) -> None:
    behaviour.dims = 512

    with pytest.raises(EmbeddingBackendError, match="512 dimensions, the index has 384"):
        await embedder.embed("x")


async def test_nobody_listening_is_not_ready() -> None:
    async with open_channel("127.0.0.1:1", max_message_mb=4) as channel:
        client = EmbeddingServiceClient(channel, address="127.0.0.1:1", timeout_s=0.3)
        embedder = GrpcEmbeddingClient(client, dims=384, ready_timeout_s=0.2)

        assert await embedder.readiness() == "not ready after 0.2 s"
        # UNAVAILABLE, or (Windows: a refused connection is retried by the OS) the deadline while connecting
        with pytest.raises((EmbeddingUnavailableError, EmbeddingTimeoutError)):
            await embedder.embed("x")

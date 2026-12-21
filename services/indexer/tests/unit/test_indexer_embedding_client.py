"""``GrpcEmbeddingClient`` against an in-process fake embedding-service: the contract, errors, deadlines, readiness."""

from __future__ import annotations

from collections.abc import AsyncIterator

import grpc
import pytest
from fakes import EmbeddingServerBehaviour, fake_embedding_server, fake_vector
from wse_indexer.domain.errors import EmbeddingError, EmbeddingUnavailableError
from wse_indexer.integration.embedding.grpc_client import GrpcEmbeddingClient


@pytest.fixture
def behaviour() -> EmbeddingServerBehaviour:
    return EmbeddingServerBehaviour()


@pytest.fixture
async def client(behaviour: EmbeddingServerBehaviour) -> AsyncIterator[GrpcEmbeddingClient]:
    async with fake_embedding_server(behaviour) as address, grpc.aio.insecure_channel(address) as channel:
        yield GrpcEmbeddingClient(channel, address=address, timeout_s=0.5)


async def test_embed_sends_the_text_and_returns_the_vector(
    client: GrpcEmbeddingClient, behaviour: EmbeddingServerBehaviour
) -> None:
    await client.wait_ready(5)

    vector = await client.embed("Elasticsearch. Elasticsearch is a search engine")

    assert behaviour.texts == ["Elasticsearch. Elasticsearch is a search engine"]
    assert list(vector) == pytest.approx(fake_vector("Elasticsearch. Elasticsearch is a search engine"))
    assert len(vector) == 384


@pytest.mark.parametrize(
    ("code", "error"),
    [
        (grpc.StatusCode.UNAVAILABLE, EmbeddingUnavailableError),
        (grpc.StatusCode.INVALID_ARGUMENT, EmbeddingError),
        (grpc.StatusCode.INTERNAL, EmbeddingError),
    ],
)
async def test_status_codes_become_indexer_errors(
    client: GrpcEmbeddingClient, behaviour: EmbeddingServerBehaviour, code: grpc.StatusCode, error: type[Exception]
) -> None:
    behaviour.abort = code

    with pytest.raises(error, match=f"{code.name}: fake failure"):
        await client.embed("text")


async def test_a_slow_answer_hits_the_deadline_without_retries(
    client: GrpcEmbeddingClient, behaviour: EmbeddingServerBehaviour
) -> None:
    behaviour.delay_s = 2

    with pytest.raises(EmbeddingUnavailableError, match="DEADLINE_EXCEEDED"):
        await client.embed("text")
    assert len(behaviour.texts) == 1  # no retry between services


async def test_nobody_listening_is_not_ready_in_time() -> None:
    async with grpc.aio.insecure_channel("127.0.0.1:1") as channel:
        client = GrpcEmbeddingClient(channel, address="127.0.0.1:1", timeout_s=0.5)

        with pytest.raises(EmbeddingUnavailableError, match=r"not ready after 0\.3 s"):
            await client.wait_ready(0.3)

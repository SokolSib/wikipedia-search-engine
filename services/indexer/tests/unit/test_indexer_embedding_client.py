"""Indexer adapter of the shared embedding client: contract errors become indexer domain errors (D-go5-4 B).
The client itself is tested in ``libs/contracts/tests/unit/test_contracts_embedding_client.py``."""

from __future__ import annotations

from collections.abc import AsyncIterator

import grpc
import pytest
from embedding_server_fakes import EmbeddingServerBehaviour, fake_embedding_server, fake_vector
from wse_contracts.embedding.client import open_channel
from wse_indexer.domain.errors import EmbeddingError, EmbeddingUnavailableError
from wse_indexer.integration.embedding.grpc_client import GrpcEmbeddingClient


@pytest.fixture
def behaviour() -> EmbeddingServerBehaviour:
    return EmbeddingServerBehaviour()


@pytest.fixture
async def client(behaviour: EmbeddingServerBehaviour) -> AsyncIterator[GrpcEmbeddingClient]:
    async with fake_embedding_server(behaviour) as address, open_channel(address, max_message_mb=4) as channel:
        yield GrpcEmbeddingClient(channel, address=address, timeout_s=0.5)


async def test_embed_returns_the_vector(client: GrpcEmbeddingClient) -> None:
    await client.wait_ready(5)

    assert list(await client.embed("Elasticsearch")) == pytest.approx(fake_vector("Elasticsearch"))


@pytest.mark.parametrize(
    ("code", "error"),
    [
        (grpc.StatusCode.UNAVAILABLE, EmbeddingUnavailableError),
        (grpc.StatusCode.RESOURCE_EXHAUSTED, EmbeddingUnavailableError),  # D43: was EmbeddingError before go 5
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


async def test_deadline_is_unavailable(client: GrpcEmbeddingClient, behaviour: EmbeddingServerBehaviour) -> None:
    behaviour.delay_s = 2

    with pytest.raises(EmbeddingUnavailableError, match="DEADLINE_EXCEEDED"):
        await client.embed("text")


async def test_nobody_listening_is_not_ready_in_time() -> None:
    async with open_channel("127.0.0.1:1", max_message_mb=4) as channel:
        client = GrpcEmbeddingClient(channel, address="127.0.0.1:1", timeout_s=0.5)

        with pytest.raises(EmbeddingUnavailableError, match=r"not ready after 0\.3 s"):
            await client.wait_ready(0.3)

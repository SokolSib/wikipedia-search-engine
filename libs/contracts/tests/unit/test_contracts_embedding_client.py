"""Shared ``EmbeddingServiceClient`` against an in-process fake embedding-service: the contract, the error classes,
deadlines without retries, readiness (D-go5-4 B)."""

from __future__ import annotations

from collections.abc import AsyncIterator

import grpc
import pytest
from embedding_server_fakes import EmbeddingServerBehaviour, fake_embedding_server, fake_vector
from wse_contracts.embedding.client import (
    EmbeddingServiceClient,
    EmbeddingServiceError,
    EmbeddingServiceRejectedError,
    EmbeddingServiceTimeoutError,
    EmbeddingServiceUnavailableError,
    open_channel,
)


@pytest.fixture
def behaviour() -> EmbeddingServerBehaviour:
    return EmbeddingServerBehaviour()


@pytest.fixture
async def client(behaviour: EmbeddingServerBehaviour) -> AsyncIterator[EmbeddingServiceClient]:
    async with fake_embedding_server(behaviour) as address, open_channel(address, max_message_mb=4) as channel:
        yield EmbeddingServiceClient(channel, address=address, timeout_s=0.5)


async def test_embed_sends_the_text_and_returns_the_vector(
    client: EmbeddingServiceClient, behaviour: EmbeddingServerBehaviour
) -> None:
    await client.wait_ready(5)

    vector = await client.embed("how search engines work")

    assert behaviour.texts == ["how search engines work"]
    assert vector == pytest.approx(list(fake_vector("how search engines work")))
    assert len(vector) == 384
    assert isinstance(vector, list)


@pytest.mark.parametrize(
    ("code", "error"),
    [
        (grpc.StatusCode.UNAVAILABLE, EmbeddingServiceUnavailableError),
        (
            grpc.StatusCode.RESOURCE_EXHAUSTED,
            EmbeddingServiceUnavailableError,
        ),  # server.max_concurrent_rpcs: overloaded
        (grpc.StatusCode.INVALID_ARGUMENT, EmbeddingServiceRejectedError),
        (grpc.StatusCode.INTERNAL, EmbeddingServiceRejectedError),
    ],
)
async def test_status_codes_become_contract_errors(
    client: EmbeddingServiceClient,
    behaviour: EmbeddingServerBehaviour,
    code: grpc.StatusCode,
    error: type[EmbeddingServiceError],
) -> None:
    behaviour.abort = code

    with pytest.raises(error, match=f"{code.name}: fake failure") as raised:
        await client.embed("text")
    assert not isinstance(raised.value, EmbeddingServiceTimeoutError)


async def test_a_slow_answer_hits_the_deadline_without_retries(
    client: EmbeddingServiceClient, behaviour: EmbeddingServerBehaviour
) -> None:
    behaviour.delay_s = 2

    with pytest.raises(EmbeddingServiceTimeoutError, match="DEADLINE_EXCEEDED"):
        await client.embed("text")
    assert len(behaviour.texts) == 1  # no retry between services
    assert issubclass(EmbeddingServiceTimeoutError, EmbeddingServiceUnavailableError)


async def test_nobody_listening_is_unavailable() -> None:
    async with open_channel("127.0.0.1:1", max_message_mb=4) as channel:
        client = EmbeddingServiceClient(channel, address="127.0.0.1:1", timeout_s=0.5)

        with pytest.raises(EmbeddingServiceUnavailableError, match=r"not ready after 0\.3 s"):
            await client.wait_ready(0.3)
        with pytest.raises(EmbeddingServiceUnavailableError):  # UNAVAILABLE, or the deadline while connecting (Windows)
            await client.embed("text")


async def test_a_closed_channel_is_unavailable_not_a_crash() -> None:
    # a /semantic request still running while search-api shuts down must not become a 500
    async with open_channel("127.0.0.1:1", max_message_mb=4) as channel:
        client = EmbeddingServiceClient(channel, address="127.0.0.1:1", timeout_s=0.5)
    with pytest.raises(EmbeddingServiceUnavailableError, match="closed"):
        await client.embed("text")
    with pytest.raises(EmbeddingServiceUnavailableError, match="closed"):
        await client.wait_ready(0.3)

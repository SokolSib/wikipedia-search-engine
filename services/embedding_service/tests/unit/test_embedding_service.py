"""Business: validation of the text, checks of the vector, error mapping (fake model)."""

from __future__ import annotations

import math

import pytest
from embedding_fakes import FakeModel
from wse_embedding_service.business.embed.embedding_service import EmbeddingService
from wse_embedding_service.domain.embedding import Embedding, TextLimits
from wse_embedding_service.domain.errors import InferenceError, InvalidTextError


def service(model: FakeModel | None = None, max_chars: int = 100) -> EmbeddingService:
    return EmbeddingService(model or FakeModel(), TextLimits(max_chars=max_chars))


async def test_returns_a_vector_of_the_model_size() -> None:
    model = FakeModel()

    embedding = await service(model).embed("Elasticsearch is a search engine")

    assert embedding.dims == 384
    assert math.isclose(embedding.norm, 1.0)
    assert model.calls == ["Elasticsearch is a search engine"]  # the text goes to the model as given


@pytest.mark.parametrize("text", ["", "   ", "\n\t"])
async def test_empty_text_is_rejected_without_calling_the_model(text: str) -> None:
    model = FakeModel()

    with pytest.raises(InvalidTextError, match="empty"):
        await service(model).embed(text)
    assert model.calls == []


async def test_text_over_the_limit_is_rejected_and_the_limit_itself_passes() -> None:
    assert (await service(max_chars=5).embed("abcde")).dims == 384

    with pytest.raises(InvalidTextError, match="6 characters, the limit is 5"):
        await service(max_chars=5).embed("abcdef")


@pytest.mark.parametrize(
    ("model", "message"),
    [
        (FakeModel(returns=[0.1] * 383), "returned 383 values, expected 384"),
        (FakeModel(returns=[math.nan] + [0.0] * 383), "NaN or infinity"),
        (FakeModel(returns=[math.inf] + [0.0] * 383), "NaN or infinity"),
        (FakeModel(error=RuntimeError("out of memory")), "fake/model failed: out of memory"),
    ],
)
async def test_bad_model_output_is_an_inference_error(model: FakeModel, message: str) -> None:
    with pytest.raises(InferenceError, match=message):
        await service(model).embed("text")


def test_embedding_value_object() -> None:
    embedding = Embedding((3.0, 4.0))

    assert (embedding.dims, embedding.norm, embedding.is_finite()) == (2, 5.0, True)
    assert not Embedding((math.nan,)).is_finite()

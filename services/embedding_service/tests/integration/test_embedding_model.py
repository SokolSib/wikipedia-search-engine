"""The real model (all-MiniLM-L6-v2 at the pinned revision): 384, length 1, meaning (HW Embedding Service).

Needs the model in the Hugging Face cache (downloaded once: locally ``%USERPROFILE%\\.cache\\huggingface``, in CI a
cached directory). Loaded once per module: about a second on CPU.
"""

from __future__ import annotations

import re
from collections.abc import Iterator

import pytest
from wse_embedding_service.business.embed.embedding_service import EmbeddingService
from wse_embedding_service.domain.embedding import TextLimits
from wse_embedding_service.domain.errors import ModelMismatchError
from wse_embedding_service.host.container import build_embedding_service, model_options
from wse_embedding_service.host.settings import SERVICE_NAME, EmbeddingServiceSettings
from wse_embedding_service.integration.model.sentence_transformer_model import SentenceTransformerModel
from wse_settings import load_settings


def settings(env: dict[str, str] | None = None) -> EmbeddingServiceSettings:
    return load_settings(SERVICE_NAME, EmbeddingServiceSettings, environ=env or {}).settings


@pytest.fixture(scope="module")
def service() -> Iterator[EmbeddingService]:
    loaded = settings()
    model = SentenceTransformerModel.load(model_options(loaded))
    yield EmbeddingService(model, TextLimits(max_chars=loaded.server.max_text_chars))
    model.close()


def cosine(a: tuple[float, ...], b: tuple[float, ...]) -> float:
    return sum(x * y for x, y in zip(a, b, strict=True))  # vectors are normalized


async def test_vector_has_384_dimensions_and_length_1(service: EmbeddingService) -> None:
    embedding = await service.embed("Elasticsearch is a search engine")

    assert embedding.dims == 384
    assert embedding.norm == pytest.approx(1.0, abs=1e-4)


async def test_same_text_same_vector(service: EmbeddingService) -> None:
    first = await service.embed("Information retrieval")

    assert (await service.embed("Information retrieval")).vector == pytest.approx(first.vector, abs=1e-6)


async def test_similar_meaning_is_closer_than_unrelated(service: EmbeddingService) -> None:
    """The example of the assignment: "How search engines work" near "Search Engine" and "Information Retrieval"."""
    query = (await service.embed("How search engines work")).vector
    related = [(await service.embed(text)).vector for text in ("Search Engine", "Information Retrieval")]
    unrelated = [(await service.embed(text)).vector for text in ("Banana bread recipe", "Ada Lovelace")]

    assert min(cosine(query, vector) for vector in related) > max(cosine(query, vector) for vector in unrelated) + 0.3


async def test_wrong_expected_dims_stops_the_start() -> None:
    with pytest.raises(ModelMismatchError, match=re.escape("returns 384 dimensions, model.expected_dims is 768")):
        async with build_embedding_service(settings({"EMBEDDING_SERVICE__MODEL__EXPECTED_DIMS": "768"})):
            pass

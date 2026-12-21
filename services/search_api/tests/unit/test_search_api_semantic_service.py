"""Бизнес-сервисы ``/semantic`` и ``/hybrid`` на fakes: валидация до любого вызова, вектор запроса, kNN и RRF."""

from __future__ import annotations

import dataclasses

import pytest
from embedding_server_fakes import fake_vector
from search_api_fakes import FakeEmbedder, FakeSearchIndex, hit, hybrid_service, semantic_service
from wse_search_api.business.semantic.semantic_service import RankedLimits
from wse_search_api.domain.errors import (
    EmbeddingTimeoutError,
    EmbeddingUnavailableError,
    InvalidQueryError,
    SearchUnavailableError,
)
from wse_search_api.domain.query import HybridParams
from wse_search_api.domain.result import SearchHit, SearchPage


def page(*titles: str) -> SearchPage:
    return SearchPage(
        hits=tuple(hit(title, 1.0 - i / 10) for i, title in enumerate(titles)), total=len(titles), took_ms=1
    )


async def test_semantic_embeds_the_normalized_query_and_runs_knn() -> None:
    index = FakeSearchIndex(page=page("Search engine", "Information retrieval"))
    embedder = FakeEmbedder()

    result = await semantic_service(index, embedder).semantic("  how   search engines work ", k=None)

    assert embedder.texts == ["how search engines work"]
    assert [item.title for item in result.hits] == ["Search engine", "Information retrieval"]
    assert result.k == 10
    (body,) = index.bodies
    assert body["knn"]["query_vector"] == pytest.approx(list(fake_vector("how search engines work")))
    assert (body["knn"]["k"], body["knn"]["num_candidates"], body["size"]) == (10, 100, 10)


@pytest.mark.parametrize(("k", "message"), [(0, "k must be between 1 and 50"), (51, "k must be between 1 and 50")])
async def test_k_out_of_range_is_rejected_before_any_call(k: int, message: str) -> None:
    index, embedder = FakeSearchIndex(), FakeEmbedder()

    with pytest.raises(InvalidQueryError, match=message):
        await semantic_service(index, embedder).semantic("x", k=k)
    assert embedder.texts == [] and index.bodies == []


@pytest.mark.parametrize("text", ["", "   ", "x" * 257])
async def test_query_limits_are_the_ones_of_search(text: str) -> None:
    embedder = FakeEmbedder()
    with pytest.raises(InvalidQueryError):
        await semantic_service(embedder=embedder).semantic(text, k=10)
    assert embedder.texts == []


async def test_debug_parameters_need_debug_mode() -> None:
    with pytest.raises(InvalidQueryError, match="debug parameters are disabled"):
        await semantic_service().semantic("x", k=10, overrides={"num_candidates": 50})


async def test_debug_overrides_in_debug_mode() -> None:
    index = FakeSearchIndex()
    await semantic_service(index, debug=True).semantic("x", k=10, overrides={"num_candidates": 15, "similarity": 0.2})
    knn = index.bodies[0]["knn"]
    assert (knn["num_candidates"], knn["similarity"]) == (15, 0.2)


@pytest.mark.parametrize("overrides", [{"num_candidates": 5}, {"title_boost": 2.0}])
async def test_bad_or_foreign_overrides_are_rejected(overrides: dict[str, object]) -> None:
    with pytest.raises(InvalidQueryError):
        await semantic_service(debug=True).semantic("x", k=10, overrides=overrides)


@pytest.mark.parametrize(
    "error", [EmbeddingUnavailableError("down"), EmbeddingTimeoutError("slow")], ids=["unavailable", "timeout"]
)
async def test_embedding_errors_propagate_without_searching(error: Exception) -> None:
    index = FakeSearchIndex()
    with pytest.raises(type(error)):
        await semantic_service(index, FakeEmbedder(error=error)).semantic("x", k=10)
    assert index.bodies == []


async def test_hybrid_fuses_bm25_and_knn_windows() -> None:
    index = FakeSearchIndex(page=page("Elasticsearch", "Kibana", "Lucene"), knn_page=page("Lucene", "Search engine"))

    result = await hybrid_service(index).hybrid("elasticsearch", k=3)

    # Lucene 1/63 + 1/61; Elasticsearch 1/61; Kibana и Search engine по 1/62: равный лучший ранг -> по url
    assert [item.title for item in result.hits] == ["Lucene", "Elasticsearch", "Kibana"]
    assert result.hits[0].score == pytest.approx(1 / 63 + 1 / 61)
    lexical, knn = sorted(index.bodies, key=lambda body: "knn" in body)
    assert (lexical["from"], lexical["size"]) == (0, 50)  # window, а не k
    assert lexical["query"]["multi_match"]["fields"] == ["title^3", "body^1"]
    assert (knn["knn"]["k"], knn["size"], knn["knn"]["num_candidates"]) == (50, 50, 500)


async def test_hybrid_fails_when_a_branch_fails() -> None:
    with pytest.raises(EmbeddingUnavailableError):
        await hybrid_service(embedder=FakeEmbedder(error=EmbeddingUnavailableError("down"))).hybrid("x", k=10)
    with pytest.raises(SearchUnavailableError):
        await hybrid_service(FakeSearchIndex(knn_error=SearchUnavailableError("es"))).hybrid("x", k=10)


async def test_hybrid_window_must_cover_k() -> None:
    service = hybrid_service(hybrid=HybridParams(window=5), limits=dataclasses.replace(RankedLimits(), max_k=50))
    with pytest.raises(InvalidQueryError, match=r"window \(5\) must not be below k \(10\)"):
        await service.hybrid("x", k=10)


async def test_hybrid_needs_a_branch_and_names_the_window() -> None:
    service = hybrid_service(debug=True)
    with pytest.raises(InvalidQueryError, match="must not both be 0"):
        await service.hybrid("x", k=5, overrides={"bm25_weight": 0.0, "knn_weight": 0.0})
    with pytest.raises(InvalidQueryError, match=r"between window \(50\)"):
        await service.hybrid("x", k=5, overrides={"num_candidates": 20})


async def test_hybrid_debug_overrides_reach_each_branch() -> None:
    index = FakeSearchIndex()
    await hybrid_service(index, debug=True).hybrid(
        "x", k=5, overrides={"window": 20, "minimum_should_match": "", "num_candidates": 40, "knn_weight": 2.0}
    )
    lexical, knn = sorted(index.bodies, key=lambda body: "knn" in body)
    assert lexical["size"] == 20
    assert "minimum_should_match" not in lexical["query"]["multi_match"]
    assert (knn["knn"]["k"], knn["knn"]["num_candidates"]) == (20, 40)


async def test_hybrid_rejects_unknown_overrides() -> None:
    with pytest.raises(InvalidQueryError, match="unknown parameters: nope"):
        await hybrid_service(debug=True).hybrid("x", k=5, overrides={"nope": 1})


async def test_a_branch_of_weight_0_is_not_run() -> None:
    # knn выключен: лежащий embedding-service не важен, ничего не векторизуется
    index = FakeSearchIndex(page=page("Elasticsearch", "Kibana"))
    embedder = FakeEmbedder(error=EmbeddingUnavailableError("down"))
    result = await hybrid_service(index, embedder, hybrid=HybridParams(knn_weight=0.0)).hybrid("x", k=2)
    assert [item.title for item in result.hits] == ["Elasticsearch", "Kibana"]
    assert embedder.texts == []
    assert ["knn" in body for body in index.bodies] == [False]

    # bm25 выключен: отправляется только kNN-поиск
    index = FakeSearchIndex(knn_page=page("Lucene"))
    result = await hybrid_service(index, hybrid=HybridParams(bm25_weight=0.0)).hybrid("x", k=2)
    assert [item.title for item in result.hits] == ["Lucene"]
    assert ["knn" in body for body in index.bodies] == [True]


@pytest.mark.parametrize(
    "overrides",
    [{"num_candidates": 15.9}, {"knn_weight": "nan"}, {"similarity": float("inf")}, {"window": "1e3"}],
)
async def test_override_values_are_exact_and_finite(overrides: dict[str, object]) -> None:
    with pytest.raises(InvalidQueryError, match="invalid value"):
        await hybrid_service(debug=True).hybrid("x", k=5, overrides=overrides)


def _tied(*urls: str) -> SearchPage:
    return SearchPage(hits=tuple(SearchHit(title=url, url=url, score=0.9) for url in urls), total=len(urls), took_ms=1)


async def test_semantic_breaks_equal_scores_by_url() -> None:
    index = FakeSearchIndex(page=SearchPage(hits=(*_tied("c", "a").hits, hit("Top", 0.95)), total=3, took_ms=1))

    result = await semantic_service(index).semantic("x", k=3)

    assert [item.url for item in result.hits] == ["https://en.wikipedia.org/wiki/Top", "a", "c"]


async def test_hybrid_ranks_knn_hits_in_the_order_of_semantic() -> None:
    # Elasticsearch возвращает равенство как c, a; RRF должен поставить a первым, как показывает /semantic
    index = FakeSearchIndex(knn_page=_tied("c", "a"))

    result = await hybrid_service(index, hybrid=HybridParams(bm25_weight=0.0)).hybrid("x", k=2)

    assert [item.url for item in result.hits] == ["a", "c"]
    assert result.hits[0].score > result.hits[1].score  # ранги 1 и 2, а не равенство, разрешённое RRF


async def test_hybrid_does_not_bound_the_overrides_of_a_branch_that_is_off() -> None:
    index = FakeSearchIndex(page=page("Elasticsearch"))

    result = await hybrid_service(index, debug=True).hybrid(
        "x", k=5, overrides={"knn_weight": 0.0, "num_candidates": 20}
    )

    assert [item.title for item in result.hits] == ["Elasticsearch"]
    with pytest.raises(InvalidQueryError, match="invalid value"):  # типы всё равно проверяются
        await hybrid_service(debug=True).hybrid("x", k=5, overrides={"knn_weight": 0.0, "num_candidates": 15.9})

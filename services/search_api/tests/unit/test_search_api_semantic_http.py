"""HTTP contract of ``/semantic`` and ``/hybrid`` and the embedding part of ``/ready`` (FastAPI ``TestClient``, fakes)."""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from search_api_fakes import FakeEmbedder, FakeSearchIndex, hit, lifespan_of, services
from wse_search_api.api.application import create_api
from wse_search_api.domain.errors import (
    EmbeddingBackendError,
    EmbeddingTimeoutError,
    EmbeddingUnavailableError,
    SearchError,
)
from wse_search_api.domain.result import SearchPage


@pytest.fixture
def index() -> FakeSearchIndex:
    return FakeSearchIndex(
        page=SearchPage(hits=(hit("Elasticsearch", 16.3), hit("Kibana", 3.7)), total=2, took_ms=1),
        knn_page=SearchPage(hits=(hit("Search engine", 0.85), hit("Information retrieval", 0.77)), total=2, took_ms=1),
    )


def client_for(
    index: FakeSearchIndex, embedder: FakeEmbedder | None = None, *, debug: bool = False
) -> Iterator[TestClient]:
    with TestClient(create_api(lifespan_of(services(index, embedder, debug=debug)), version="test")) as client:
        yield client


@pytest.fixture
def client(index: FakeSearchIndex) -> Iterator[TestClient]:
    yield from client_for(index)


def test_semantic_answers_exactly_the_assignment_shape(client: TestClient, index: FakeSearchIndex) -> None:
    response = client.get("/semantic", params={"q": "how search engines work", "k": 10})

    assert response.status_code == 200
    assert response.json() == {
        "hits": [
            {"title": "Search engine", "url": "https://en.wikipedia.org/wiki/Search_engine", "score": 0.85},
            {
                "title": "Information retrieval",
                "url": "https://en.wikipedia.org/wiki/Information_retrieval",
                "score": 0.77,
            },
        ]
    }
    assert index.bodies[0]["knn"]["k"] == 10


def test_k_is_optional(client: TestClient, index: FakeSearchIndex) -> None:
    assert client.get("/semantic", params={"q": "x"}).status_code == 200
    assert index.bodies[0]["knn"]["k"] == 10


@pytest.mark.parametrize("path", ["/semantic", "/hybrid"])
@pytest.mark.parametrize("params", [{"q": "x", "k": 0}, {"q": "x", "k": 51}, {"q": " "}, {"q": "x", "k": "ten"}, {}])
def test_bad_requests_are_422(client: TestClient, path: str, params: dict[str, str | int | float]) -> None:
    response = client.get(path, params=params)
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"


@pytest.mark.parametrize("path", ["/semantic", "/hybrid"])
@pytest.mark.parametrize(
    ("error", "status", "code"),
    [
        (EmbeddingUnavailableError("embedding-service is unavailable"), 503, "embedding_unavailable"),
        (EmbeddingTimeoutError("embedding-service did not answer in time"), 504, "embedding_timeout"),
        (EmbeddingBackendError("embedding-service returned 512 dimensions"), 502, "embedding_error"),
    ],
)
def test_embedding_errors_map_to_statuses(
    index: FakeSearchIndex, path: str, error: SearchError, status: int, code: str
) -> None:
    for client in client_for(index, FakeEmbedder(error=error)):
        response = client.get(path, params={"q": "x"})
        assert response.status_code == status
        assert response.json() == {"error": {"code": code, "message": str(error)}}


def test_bm25_search_works_without_embedding_service(index: FakeSearchIndex) -> None:
    for client in client_for(
        index, FakeEmbedder(error=EmbeddingUnavailableError("down"), ready="not ready after 0.3 s")
    ):
        assert client.get("/search", params={"q": "elasticsearch"}).status_code == 200
        ready = client.get("/ready")
        assert ready.status_code == 503
        assert ready.json()["checks"] == {"elasticsearch": "ok", "index": "ok", "embedding": "not ready after 0.3 s"}


def test_ready_lists_embedding(client: TestClient) -> None:
    assert client.get("/ready").json() == {
        "status": "ready",
        "checks": {"elasticsearch": "ok", "index": "ok", "embedding": "ok"},
    }


def test_hybrid_answers_the_same_shape_with_rrf_scores(client: TestClient) -> None:
    body = client.get("/hybrid", params={"q": "elasticsearch", "k": 3}).json()

    assert list(body) == ["hits"]
    assert [item["title"] for item in body["hits"]] == ["Elasticsearch", "Search engine", "Information retrieval"]
    assert body["hits"][0]["score"] == pytest.approx(1 / 61)


@pytest.mark.parametrize(
    ("path", "params"),
    [
        ("/semantic", {"num_candidates": 200}),
        ("/semantic", {"similarity": 0.3}),
        ("/hybrid", {"rank_constant": 10}),
        ("/hybrid", {"minimum_should_match": ""}),
    ],
)
def test_debug_parameters_need_debug_mode(client: TestClient, path: str, params: dict[str, str | int | float]) -> None:
    response = client.get(path, params={"q": "x", **params})
    assert response.status_code == 422
    assert "debug parameters are disabled" in response.json()["error"]["message"]


def test_debug_parameters_in_debug_mode(index: FakeSearchIndex) -> None:
    for client in client_for(index, debug=True):
        assert client.get("/semantic", params={"q": "x", "num_candidates": 200, "similarity": 0.3}).status_code == 200
        knn = index.bodies[-1]["knn"]
        assert (knn["num_candidates"], knn["similarity"]) == (200, 0.3)
        hybrid = client.get("/hybrid", params={"q": "x", "rank_constant": 1, "window": 60, "operator": "and"})
        assert hybrid.status_code == 200
        lexical = next(body for body in index.bodies[-2:] if "query" in body)
        assert (lexical["size"], lexical["query"]["multi_match"]["operator"]) == (60, "and")


@pytest.mark.parametrize(
    ("path", "params"),
    [
        ("/semantic", {"num_candidates": 0}),
        ("/semantic", {"num_candidates": 10_001}),
        ("/semantic", {"similarity": 1.5}),
        ("/semantic", {"num_candidates": 5}),  # below k = 10: Elasticsearch would answer 400
        ("/hybrid", {"window": 201}),
        ("/hybrid", {"knn_weight": -1}),
        ("/hybrid", {"window": 5}),  # below k
    ],
)
def test_debug_parameter_values_are_validated(
    index: FakeSearchIndex, path: str, params: dict[str, str | int | float]
) -> None:
    for client in client_for(index, debug=True):
        assert client.get(path, params={"q": "x", **params}).status_code == 422


def test_openapi_documents_both_endpoints(client: TestClient) -> None:
    paths = client.get("/openapi.json").json()["paths"]
    assert {"/search", "/semantic", "/hybrid"} <= set(paths)
    names = {parameter["name"] for parameter in paths["/hybrid"]["get"]["parameters"]}
    assert {"q", "k", "rank_constant", "window", "title_boost", "minimum_should_match"} <= names


@pytest.mark.parametrize("debug", [False, True])
@pytest.mark.parametrize(
    ("path", "params", "unknown"),
    [
        ("/semantic", {"q": "x", "minimum_should_match": ""}, "minimum_should_match"),  # a BM25 knob on kNN
        ("/semantic", {"q": "x", "size": 20}, "size"),
        ("/search", {"q": "x", "rank_constant": 10}, "rank_constant"),
        ("/hybrid", {"q": "x", "rank_constnt": 10}, "rank_constnt"),  # a typo
    ],
)
def test_unknown_parameters_are_422_not_ignored(
    index: FakeSearchIndex, debug: bool, path: str, params: dict[str, str | int], unknown: str
) -> None:
    for client in client_for(index, debug=debug):
        response = client.get(path, params=params)
    assert response.status_code == 422
    assert response.json()["error"] == {"code": "validation_error", "message": f"unknown parameters: {unknown}"}
    assert index.bodies == []

"""HTTP contract through FastAPI ``TestClient`` with a fake index: response shape, status codes, error format."""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from search_api_fakes import FakeSearchIndex, hit, lifespan_of, services
from wse_search_api.api.application import create_api
from wse_search_api.domain.errors import (
    IndexUnavailableError,
    SearchBackendError,
    SearchError,
    SearchTimeoutError,
    SearchUnavailableError,
)
from wse_search_api.domain.result import SearchHit, SearchPage


@pytest.fixture
def index() -> FakeSearchIndex:
    return FakeSearchIndex(
        page=SearchPage(hits=(hit("Elasticsearch", 16.33), hit("Kibana", 3.68)), total=17, took_ms=3)
    )


def client_for(index: FakeSearchIndex, *, debug: bool = False) -> Iterator[TestClient]:
    with TestClient(create_api(lifespan_of(services(index, debug=debug)), version="test")) as client:
        yield client


@pytest.fixture
def client(index: FakeSearchIndex) -> Iterator[TestClient]:
    yield from client_for(index)


def test_search_answers_the_assignment_shape_plus_paging(client: TestClient) -> None:
    response = client.get("/search", params={"q": "elasticsearch", "from": 0, "size": 10})
    assert response.status_code == 200
    assert response.json() == {
        "hits": [
            {"title": "Elasticsearch", "url": "https://en.wikipedia.org/wiki/Elasticsearch", "score": 16.33},
            {"title": "Kibana", "url": "https://en.wikipedia.org/wiki/Kibana", "score": 3.68},
        ],
        "total": 17,
        "from": 0,
        "size": 10,
    }


def test_from_and_size_are_optional(client: TestClient, index: FakeSearchIndex) -> None:
    body = client.get("/search", params={"q": "x"}).json()
    assert (body["from"], body["size"]) == (0, 10)
    assert (index.bodies[0]["from"], index.bodies[0]["size"]) == (0, 10)


@pytest.mark.parametrize(
    ("params", "loc"),
    [
        ({}, "query.q"),
        ({"q": "x", "from": "abc"}, "query.from"),
        ({"q": "x", "size": "ten"}, "query.size"),
    ],
)
def test_type_errors_are_422_in_one_format(client: TestClient, params: dict[str, str], loc: str) -> None:
    response = client.get("/search", params=params)
    assert response.status_code == 422
    error = response.json()["error"]
    assert error["code"] == "validation_error"
    assert [d["loc"] for d in error["details"]] == [loc]


@pytest.mark.parametrize(
    "params", [{"q": "   "}, {"q": "x", "size": 0}, {"q": "x", "size": 51}, {"q": "x", "from": -1}]
)
def test_limit_errors_are_422(client: TestClient, params: dict[str, str | int]) -> None:
    response = client.get("/search", params=params)
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"


def test_deep_paging_is_400(client: TestClient) -> None:
    response = client.get("/search", params={"q": "x", "from": 9_995, "size": 10})
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "result_window_exceeded"


@pytest.mark.parametrize(
    ("error", "status", "code"),
    [
        (IndexUnavailableError("no alias"), 503, "index_unavailable"),
        (SearchUnavailableError("down"), 503, "search_unavailable"),
        (SearchTimeoutError("slow"), 504, "search_timeout"),
        (SearchBackendError("400 parsing"), 502, "search_backend_error"),
    ],
)
def test_backend_errors_map_to_statuses(index: FakeSearchIndex, error: SearchError, status: int, code: str) -> None:
    index.error = error
    for client in client_for(index):
        response = client.get("/search", params={"q": "x"})
        assert response.status_code == status
        assert response.json() == {"error": {"code": code, "message": str(error)}}


def test_debug_parameters_are_rejected_without_debug_mode(client: TestClient) -> None:
    response = client.get("/search", params={"q": "x", "title_boost": 5})
    assert response.status_code == 422
    assert "disabled" in response.json()["error"]["message"]


def test_debug_parameters_and_explain_in_debug_mode(index: FakeSearchIndex) -> None:
    for client in client_for(index, debug=True):
        response = client.get(
            "/search",
            params={"q": "x", "title_boost": 5, "type": "most_fields", "fuzziness": "AUTO", "explain": "true"},
        )
        assert response.status_code == 200
    multi_match = index.bodies[0]["query"]["multi_match"]
    assert multi_match["fields"] == ["title^5", "body^1"]
    assert multi_match["type"] == "most_fields"
    assert multi_match["fuzziness"] == "AUTO"
    assert index.bodies[0]["explain"] is True


def test_debug_parameter_values_are_validated(index: FakeSearchIndex) -> None:
    for client in client_for(index, debug=True):
        assert client.get("/search", params={"q": "x", "type": "phrase"}).status_code == 422
        assert client.get("/search", params={"q": "x", "fuzziness": "7"}).status_code == 422
        assert client.get("/search", params={"q": "x", "tie_breaker": 2}).status_code == 422


def test_health_and_ready(client: TestClient) -> None:
    assert client.get("/health").json() == {"status": "ok"}
    ready = client.get("/ready")
    assert ready.status_code == 200
    assert ready.json()["status"] == "ready"


def test_not_ready_is_503_with_the_reason(index: FakeSearchIndex) -> None:
    index.checks["index"] = "alias 'wiki_pages' does not exist (run the indexer)"
    for client in client_for(index):
        response = client.get("/ready")
        assert response.status_code == 503
        assert response.json()["checks"]["index"].startswith("alias")


def test_health_and_ready_answer_head_probes(client: TestClient) -> None:
    assert client.head("/health").status_code == 200
    assert client.head("/ready").status_code == 200


def test_wrong_method_is_405_with_allow(client: TestClient) -> None:
    response = client.post("/search", params={"q": "x"})
    assert response.status_code == 405
    assert response.json()["error"]["code"] == "method_not_allowed"
    assert response.headers["allow"] == "GET"


def test_unexpected_error_is_500_without_details(index: FakeSearchIndex) -> None:
    index.error = RuntimeError("secret internals")
    app = create_api(lifespan_of(services(index)), version="test")
    with TestClient(app, raise_server_exceptions=False) as client:
        response = client.get("/search", params={"q": "x"})
    assert response.status_code == 500
    assert response.json() == {"error": {"code": "internal_error", "message": "internal error"}}


def test_explain_needs_debug_mode(client: TestClient) -> None:
    assert client.get("/search", params={"q": "x", "explain": "true"}).status_code == 422
    assert client.get("/search", params={"q": "x", "explain": "false"}).status_code == 200


def test_explanation_is_returned_only_when_present(index: FakeSearchIndex) -> None:
    explained = SearchHit(title="T", url="u", score=1.0, explanation={"value": 1.0, "description": "sum of:"})
    index.page = SearchPage(hits=(explained, hit("Plain", 0.5)), total=2, took_ms=1)
    for client in client_for(index, debug=True):
        hits = client.get("/search", params={"q": "x", "explain": "true"}).json()["hits"]
        assert hits[0]["explanation"]["description"] == "sum of:"
        assert "explanation" not in hits[1]


def test_debug_bounds_match_the_settings_schema(index: FakeSearchIndex) -> None:
    for client in client_for(index, debug=True):
        assert client.get("/search", params={"q": "x", "title_boost": 21}).status_code == 422
        assert client.get("/search", params={"q": "x", "fuzziness_max_terms": 33}).status_code == 422
        assert client.get("/search", params={"q": "x", "fuzziness": ""}).status_code == 200  # switches it off


def test_unknown_path_uses_the_error_format(client: TestClient) -> None:
    response = client.get("/nope")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "not_found"


def test_openapi_documents_the_from_parameter(client: TestClient) -> None:
    parameters = client.get("/openapi.json").json()["paths"]["/search"]["get"]["parameters"]
    assert {"q", "from", "size"} <= {p["name"] for p in parameters}


def test_openapi_documents_ready_503_without_head_duplicates(client: TestClient) -> None:
    paths = client.get("/openapi.json").json()["paths"]
    assert "503" in paths["/ready"]["get"]["responses"]
    assert set(paths["/health"]) == {"get"}

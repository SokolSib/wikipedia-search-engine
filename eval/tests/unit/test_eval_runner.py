"""Runner over a fake search-api (``httpx.MockTransport``): the endpoint and its size parameter, stability."""

from __future__ import annotations

import httpx
import pytest
from wse_eval.golden import GoldenQuery
from wse_eval.runner import run_eval, search

WIKI = "https://en.wikipedia.org/wiki/"


def client_answering(seen: list[httpx.Request]) -> httpx.Client:
    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={"hits": [{"title": "A", "url": WIKI + "A", "score": 1.0}]})

    return httpx.Client(transport=httpx.MockTransport(handler), base_url="http://api")


@pytest.mark.parametrize(
    ("endpoint", "expected"),
    [
        ("search", {"q": "x", "from": "0", "size": "5", "minimum_should_match": ""}),
        ("semantic", {"q": "x", "k": "5", "minimum_should_match": ""}),
        ("hybrid", {"q": "x", "k": "5", "minimum_should_match": ""}),
    ],
)
def test_endpoint_and_its_size_parameter(endpoint: str, expected: dict[str, str]) -> None:
    seen: list[httpx.Request] = []
    with client_answering(seen) as client:
        ranked, _ = search(client, "x", size=5, params={"minimum_should_match": ""}, endpoint=endpoint)
    assert ranked == ("A",)
    assert seen[0].url.path == f"/{endpoint}"
    assert dict(seen[0].url.params) == expected


def test_unknown_endpoint_is_rejected() -> None:
    with client_answering([]) as client, pytest.raises(ValueError, match="endpoint must be one of"):
        search(client, "x", size=5, params={}, endpoint="nope")


def test_report_carries_the_endpoint() -> None:
    query = GoldenQuery(id="q01", text="x", kind="navigational", judgments={"A": 2})
    with client_answering([]) as client:
        report = run_eval(client, [query], params={}, k=10, repeat=2, endpoint="semantic")
    assert report.endpoint == "semantic"
    assert report.stable
    assert report.summary.mrr == 1.0

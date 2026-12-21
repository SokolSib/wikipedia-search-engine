"""``EsSearchIndex`` error mapping and readiness without Elasticsearch: a stub client raises what the real one raises."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest
from elastic_transport import ApiResponseMeta, HttpHeaders, NodeConfig
from elasticsearch import ApiError, ConnectionError, ConnectionTimeout, NotFoundError
from wse_contracts.index_schema import SCHEMA_VERSION
from wse_search_api.domain.errors import (
    IndexUnavailableError,
    SearchBackendError,
    SearchError,
    SearchTimeoutError,
    SearchUnavailableError,
)
from wse_search_api.integration.elasticsearch.search_index import EsSearchIndex

_NODE = NodeConfig("http", "localhost", 9200)


def _meta(status: int) -> ApiResponseMeta:
    return ApiResponseMeta(status=status, http_version="1.1", headers=HttpHeaders(), duration=0.0, node=_NODE)


def _response(**overrides: Any) -> dict[str, Any]:
    response: dict[str, Any] = {
        "took": 3,
        "timed_out": False,
        "_shards": {"total": 1, "successful": 1, "skipped": 0, "failed": 0},
        "hits": {
            "total": {"value": 1, "relation": "eq"},
            "hits": [{"_score": 2.5, "_source": {"title": "T", "url": "u"}}],
        },
    }
    response.update(overrides)
    return response


class _StubClient:
    """``search`` and ``indices.get_mapping`` (``outcome`` is the response body or the exception to raise)."""

    def __init__(self, outcome: dict[str, Any] | Exception) -> None:
        self._outcome = outcome
        self.calls: list[dict[str, Any]] = []
        self.options_calls: list[dict[str, Any]] = []
        self.indices = SimpleNamespace(get_mapping=self._get_mapping)

    def options(self, **kwargs: Any) -> _StubClient:
        self.options_calls.append(kwargs)
        return self

    async def search(self, **kwargs: Any) -> dict[str, Any]:
        self.calls.append(kwargs)
        if isinstance(self._outcome, Exception):
            raise self._outcome
        return self._outcome

    async def _get_mapping(self, **kwargs: Any) -> SimpleNamespace:
        self.calls.append(kwargs)
        if isinstance(self._outcome, Exception):
            raise self._outcome
        return SimpleNamespace(body=self._outcome)  # ObjectApiResponse.body


def _index(outcome: dict[str, Any] | Exception) -> tuple[EsSearchIndex, _StubClient]:
    client = _StubClient(outcome)
    index = EsSearchIndex(client, alias="wiki_pages", request_timeout_s=1.0, embedding_dims=384)  # type: ignore[arg-type]
    return index, client


def _mapping(*, version: int = SCHEMA_VERSION, dims: int = 384) -> dict[str, Any]:
    return {"mappings": {"_meta": {"schema_version": version}, "properties": {"embedding": {"dims": dims}}}}


async def test_search_maps_body_to_client_arguments() -> None:
    index, client = _index(_response())
    page = await index.search({"query": {"match_all": {}}, "from": 10, "size": 5, "_source": ["title"]})
    assert client.calls == [
        {"index": "wiki_pages", "query": {"match_all": {}}, "from_": 10, "size": 5, "source": ["title"]}
    ]
    assert (page.total, page.took_ms, page.hits[0].title, page.hits[0].score) == (1, 3, "T", 2.5)


@pytest.mark.parametrize(
    ("raised", "expected"),
    [
        (NotFoundError("index_not_found_exception", _meta(404), {}), IndexUnavailableError),
        (ConnectionTimeout("read timed out"), SearchTimeoutError),  # a TransportError subclass: must win over it
        (ConnectionError("connection refused"), SearchUnavailableError),
        (ApiError("es_rejected_execution_exception", _meta(429), {}), SearchUnavailableError),
        (ApiError("circuit_breaking_exception", _meta(503), {}), SearchUnavailableError),
        (ApiError("search_phase_execution_exception", _meta(400), {}), SearchBackendError),
        (ApiError("internal", _meta(500), {}), SearchBackendError),
    ],
)
async def test_client_errors_map_to_domain_errors(raised: Exception, expected: type[SearchError]) -> None:
    index, _ = _index(raised)
    with pytest.raises(expected):
        await index.search({"query": {"match_all": {}}})


async def test_shard_timeout_is_a_timeout() -> None:
    index, _ = _index(_response(timed_out=True))
    with pytest.raises(SearchTimeoutError):
        await index.search({"query": {"match_all": {}}, "timeout": "500ms"})


async def test_failed_shards_are_not_served() -> None:
    index, _ = _index(_response(_shards={"total": 2, "successful": 1, "skipped": 0, "failed": 1}))
    with pytest.raises(SearchBackendError):
        await index.search({"query": {"match_all": {}}})


async def test_suggest_reads_articles_and_the_first_option_of_each_fixed_word() -> None:
    suggest = {
        "did_you_mean": [
            {"text": "how", "offset": 0, "length": 3, "options": []},
            {"text": "elasticsearh", "offset": 4, "length": 12, "options": [{"text": "elasticsearch", "score": 0.9}]},
        ]
    }
    index, _ = _index(_response(suggest=suggest))

    page = await index.suggest({"query": {"match_all": {}}})

    assert [(a.title, a.url) for a in page.articles] == [("T", "u")]
    assert [(c.offset, c.length, c.text) for c in page.corrections] == [(4, 12, "elasticsearch")]
    assert page.took_ms == 3


@pytest.mark.parametrize(
    ("raised", "expected"),
    [
        (NotFoundError("index_not_found_exception", _meta(404), {}), IndexUnavailableError),
        (ConnectionError("connection refused"), SearchUnavailableError),
        (ApiError("internal", _meta(500), {}), SearchBackendError),
    ],
)
async def test_suggest_maps_errors_like_search(raised: Exception, expected: type[SearchError]) -> None:
    index, _ = _index(raised)
    with pytest.raises(expected):
        await index.suggest({"query": {"match_all": {}}})


async def test_ready_index_uses_the_search_timeout() -> None:
    index, client = _index({"wiki_pages_v3": _mapping()})

    readiness = await index.readiness()

    assert readiness.checks == {"elasticsearch": "ok", "index": "ok"}
    assert client.calls == [{"index": "wiki_pages"}]
    assert client.options_calls == [{"request_timeout": 1.0}]  # not the client default of 10 s


async def test_index_built_with_other_dims_is_not_ready() -> None:
    index, _ = _index({"wiki_pages_v3": _mapping(dims=768)})

    readiness = await index.readiness()

    assert not readiness.ready
    assert readiness.checks["index"] == "index embedding dims 768 in wiki_pages_v3, query vectors 384"


async def test_wrong_schema_version_is_named_first() -> None:
    index, _ = _index({"wiki_pages_v1": _mapping(version=1, dims=768)})

    assert (await index.readiness()).checks["index"] == f"schema_version != {SCHEMA_VERSION} in wiki_pages_v1"


@pytest.mark.parametrize(
    ("raised", "checks"),
    [
        (
            NotFoundError("index_not_found_exception", _meta(404), {}),
            {"elasticsearch": "ok", "index": "alias 'wiki_pages' does not exist (run the indexer)"},
        ),
        (ApiError("security_exception", _meta(403), {}), {"elasticsearch": "error (403)", "index": "unknown"}),
        (ConnectionError("connection refused"), {"elasticsearch": "unreachable", "index": "unknown"}),
    ],
)
async def test_readiness_names_what_failed(raised: Exception, checks: dict[str, str]) -> None:
    index, _ = _index(raised)

    assert (await index.readiness()).checks == checks

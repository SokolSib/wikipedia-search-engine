"""search-api assembled by ``host.container`` against real Elasticsearch, on a temporary index built from the contract.

Acceptance of the assignment: title outweighs body (the "Distributed Systems / Random article" example, AC-2),
ordering by score (AC-3), paging without overlaps (AC-4); plus: no alias -> 503 and not ready (AC-5, AC-6).
Every test uses its own alias ``test_<hex>_wiki_pages`` and deletes its index.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from pathlib import Path

import pytest
from elasticsearch import Elasticsearch
from fastapi.testclient import TestClient
from wse_contracts.index_schema import IndexOptions, build_index_body, version_name
from wse_search_api.api.application import create_api
from wse_search_api.domain.errors import SearchUnavailableError
from wse_search_api.host.container import build_search_service
from wse_search_api.host.settings import SERVICE_NAME, SearchApiSettings
from wse_settings import SettingsModel, load_settings
from wse_settings.sections import ElasticsearchSettings

CONFIG_DIR = Path(__file__).parents[4] / "config"
DOCS = [
    (1, "Distributed Systems", "Lorem ipsum dolor sit amet."),
    (2, "Random article", "This text is about distributed systems and nothing else."),
    *[(10 + n, f"Filler {n}", f"Shared filler words about systems, number {n}.") for n in range(25)],
]


@pytest.fixture
def alias() -> str:
    return f"test_{uuid.uuid4().hex[:10]}_wiki_pages"


@pytest.fixture
def es(harness_settings: SettingsModel, alias: str) -> Iterator[Elasticsearch]:
    client = Elasticsearch(harness_settings.elasticsearch.url)  # type: ignore[attr-defined]
    try:
        yield client
    finally:
        names = list(client.indices.get(index=f"{alias}*", allow_no_indices=True).body)
        if names:
            client.indices.delete(index=",".join(names))
        client.close()


@pytest.fixture
def indexed(es: Elasticsearch, alias: str) -> str:
    index = version_name(alias, 1)
    es.indices.create(index=index, **build_index_body(IndexOptions()))
    for doc_id, title, body in DOCS:
        url = f"https://en.wikipedia.org/wiki/{title.replace(' ', '_')}"
        es.index(index=index, id=str(doc_id), document={"id": doc_id, "url": url, "title": title, "body": body})
    es.indices.refresh(index=index)
    es.indices.update_aliases(actions=[{"add": {"index": index, "alias": alias}}])
    return alias


def settings_for(harness: SettingsModel, alias: str, **debug: bool) -> SearchApiSettings:
    base = load_settings(SERVICE_NAME, SearchApiSettings, config_dir=CONFIG_DIR).settings
    return base.model_copy(
        update={
            "elasticsearch": harness.elasticsearch,  # type: ignore[attr-defined]
            "index": base.index.model_copy(update={"alias": alias}),
            "debug": base.debug.model_copy(update={"allow_param_overrides": debug.get("debug", False)}),
        }
    )


def client_for(settings: SearchApiSettings) -> TestClient:
    return TestClient(create_api(lambda: build_search_service(settings), version="test"))


def test_title_outweighs_body_as_in_the_assignment(harness_settings: SettingsModel, indexed: str) -> None:
    with client_for(settings_for(harness_settings, indexed)) as client:
        hits = client.get("/search", params={"q": "distributed systems"}).json()["hits"]
    titles = [hit["title"] for hit in hits]
    assert titles[:2] == ["Distributed Systems", "Random article"]
    assert hits[0]["score"] > hits[1]["score"]


def test_with_equal_boosts_the_body_match_could_win(harness_settings: SettingsModel, indexed: str) -> None:
    """Control for the test above: the order comes from title^3, not from the documents."""
    with client_for(settings_for(harness_settings, indexed, debug=True)) as client:
        plain = client.get("/search", params={"q": "distributed systems", "title_boost": 1}).json()["hits"]
        boosted = client.get("/search", params={"q": "distributed systems"}).json()["hits"]
    score = {hit["title"]: hit["score"] for hit in plain}
    boosted_score = {hit["title"]: hit["score"] for hit in boosted}
    gap_plain = score["Distributed Systems"] - score["Random article"]
    gap_boosted = boosted_score["Distributed Systems"] - boosted_score["Random article"]
    assert gap_boosted > gap_plain


def test_hits_are_sorted_and_pages_do_not_overlap(harness_settings: SettingsModel, indexed: str) -> None:
    with client_for(settings_for(harness_settings, indexed)) as client:
        top = client.get("/search", params={"q": "systems", "size": 20}).json()
        first = client.get("/search", params={"q": "systems", "from": 0, "size": 10}).json()
        second = client.get("/search", params={"q": "systems", "from": 10, "size": 10}).json()
    scores = [hit["score"] for hit in top["hits"]]
    assert scores == sorted(scores, reverse=True)
    assert top["total"] == 27
    urls = [hit["url"] for hit in first["hits"]] + [hit["url"] for hit in second["hits"]]
    assert len(set(urls)) == 20
    assert urls == [hit["url"] for hit in top["hits"]]  # equal filler scores: the id tie-break keeps pages stable


def test_explain_in_debug_mode(harness_settings: SettingsModel, indexed: str) -> None:
    with client_for(settings_for(harness_settings, indexed, debug=True)) as client:
        hit = client.get("/search", params={"q": "lorem", "explain": "true"}).json()["hits"][0]
    assert "value" in hit["explanation"]


def test_ready_and_schema_check(harness_settings: SettingsModel, indexed: str) -> None:
    with client_for(settings_for(harness_settings, indexed)) as client:
        assert client.get("/ready").json() == {"status": "ready", "checks": {"elasticsearch": "ok", "index": "ok"}}


def test_missing_alias_starts_but_is_not_ready(harness_settings: SettingsModel, alias: str, es: Elasticsearch) -> None:
    with client_for(settings_for(harness_settings, alias)) as client:
        ready = client.get("/ready")
        search = client.get("/search", params={"q": "x"})
    assert ready.status_code == 503
    assert "does not exist" in ready.json()["checks"]["index"]
    assert search.status_code == 503
    assert search.json()["error"]["code"] == "index_unavailable"


def test_index_of_another_schema_is_not_ready(harness_settings: SettingsModel, alias: str, es: Elasticsearch) -> None:
    es.indices.create(index=version_name(alias, 1), mappings={"_meta": {"schema_version": 999}})
    es.indices.update_aliases(actions=[{"add": {"index": version_name(alias, 1), "alias": alias}}])
    with client_for(settings_for(harness_settings, alias)) as client:
        ready = client.get("/ready")
    assert ready.status_code == 503
    assert "schema_version" in ready.json()["checks"]["index"]


def test_unreachable_elasticsearch_fails_the_start(harness_settings: SettingsModel, alias: str) -> None:
    settings = settings_for(harness_settings, alias).model_copy(
        update={"elasticsearch": ElasticsearchSettings(url="http://127.0.0.1:9", request_timeout_s=1)}
    )
    with pytest.raises(SearchUnavailableError), client_for(settings):
        pass

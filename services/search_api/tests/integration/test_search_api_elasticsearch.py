"""search-api assembled by ``host.container`` against real Elasticsearch, on a temporary index built from the contract.

Acceptance of the assignment: title outweighs body (the "Distributed Systems / Random article" example, AC-2),
ordering by score (AC-3), paging without overlaps (AC-4); plus: no alias -> 503 and not ready (AC-5, AC-6).
go 5: ``/semantic`` runs a real kNN on the ``embedding`` field and ``/hybrid`` fuses it with BM25; the query vector
comes over gRPC from the fake embedding-service of ``embedding_server_fakes`` (deterministic vectors, no model): a
document whose vector is the one of the query text is its nearest neighbour (cosine 1, ``_score`` 1).
Every test uses its own alias ``test_<hex>_wiki_pages`` and deletes its index.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from pathlib import Path

import pytest
from elasticsearch import Elasticsearch
from embedding_server_fakes import EmbeddingServerBehaviour, fake_embedding_server_in_thread, fake_vector
from fastapi.testclient import TestClient
from wse_contracts.index_schema import IndexOptions, build_index_body, version_name
from wse_search_api.api.application import create_api
from wse_search_api.domain.errors import SearchUnavailableError
from wse_search_api.host.container import build_services
from wse_search_api.host.settings import SERVICE_NAME, SearchApiSettings
from wse_settings import SettingsModel, load_settings
from wse_settings.sections import ElasticsearchSettings

CONFIG_DIR = Path(__file__).parents[4] / "config"
DOCS = [
    (1, "Distributed Systems", "Lorem ipsum dolor sit amet."),
    (2, "Random article", "This text is about distributed systems and nothing else."),
    *[(10 + n, f"Filler {n}", f"Shared filler words about systems, number {n}.") for n in range(25)],
]
# Text whose fake vector a document gets; by default its title. Filler 5 "means" the assignment query, Filler 7 means
# "distributed systems" without saying it in the title (kNN finds it, BM25 ranks it among the fillers).
VECTOR_TEXT = {15: "how search engines work", 17: "distributed systems"}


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
        vector = list(fake_vector(VECTOR_TEXT.get(doc_id, title)))
        document = {"id": doc_id, "url": url, "title": title, "body": body, "embedding": vector}
        es.index(index=index, id=str(doc_id), document=document)
    es.indices.refresh(index=index)
    es.indices.update_aliases(actions=[{"add": {"index": index, "alias": alias}}])
    return alias


@pytest.fixture
def embedding() -> Iterator[str]:
    """Address of a fake embedding-service for the whole test."""
    with fake_embedding_server_in_thread(EmbeddingServerBehaviour()) as address:
        yield address


def settings_for(
    harness: SettingsModel, alias: str, *, embedding: str = "127.0.0.1:1", debug: bool = False
) -> SearchApiSettings:
    base = load_settings(SERVICE_NAME, SearchApiSettings, config_dir=CONFIG_DIR).settings
    return base.model_copy(
        update={
            "elasticsearch": harness.elasticsearch,  # type: ignore[attr-defined]
            "index": base.index.model_copy(update={"alias": alias}),
            # a live fake gets time to connect; the unreachable default must not slow every start down
            "embedding": base.embedding.model_copy(
                update={"address": embedding, "ready_timeout_ms": 2000 if embedding != "127.0.0.1:1" else 200}
            ),
            "debug": base.debug.model_copy(update={"allow_param_overrides": debug}),
        }
    )


def client_for(settings: SearchApiSettings) -> TestClient:
    return TestClient(create_api(lambda: build_services(settings), version="test"))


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


def test_ready_and_schema_check(harness_settings: SettingsModel, indexed: str, embedding: str) -> None:
    with client_for(settings_for(harness_settings, indexed, embedding=embedding)) as client:
        assert client.get("/ready").json() == {
            "status": "ready",
            "checks": {"elasticsearch": "ok", "index": "ok", "embedding": "ok"},
        }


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


def test_semantic_runs_knn_and_finds_the_nearest_vector(
    harness_settings: SettingsModel, indexed: str, embedding: str
) -> None:
    with client_for(settings_for(harness_settings, indexed, embedding=embedding)) as client:
        response = client.get("/semantic", params={"q": "how search engines work", "k": 5})
    assert response.status_code == 200
    body = response.json()
    assert list(body) == ["hits"]
    hits = body["hits"]
    assert len(hits) == 5
    assert hits[0]["title"] == "Filler 5"  # no word of the query in it: found by meaning (its vector)
    assert hits[0]["score"] == pytest.approx(1.0, abs=1e-4)  # _score of cosine = (1 + cos) / 2, cos = 1
    scores = [hit["score"] for hit in hits]
    assert scores == sorted(scores, reverse=True)
    assert all(0 <= score <= 1 for score in scores)


def test_semantic_k_and_num_candidates(harness_settings: SettingsModel, indexed: str, embedding: str) -> None:
    with client_for(settings_for(harness_settings, indexed, embedding=embedding, debug=True)) as client:
        default = client.get("/semantic", params={"q": "how search engines work"}).json()["hits"]
        exact = client.get("/semantic", params={"q": "how search engines work", "k": 27, "num_candidates": 27}).json()[
            "hits"
        ]
        one = client.get("/semantic", params={"q": "how search engines work", "k": 1}).json()["hits"]
    assert len(default) == 10  # knn.default_k
    assert len(exact) == 27  # the whole index
    assert [hit["title"] for hit in one] == ["Filler 5"]
    assert [hit["url"] for hit in default] == [hit["url"] for hit in exact[:10]]


def test_hybrid_is_rrf_of_the_bm25_and_knn_lists(harness_settings: SettingsModel, indexed: str, embedding: str) -> None:
    """Oracle: the fusion of the two lists the service answers on its own endpoints (window 50 > 27 documents)."""
    query = {"q": "distributed systems"}
    with client_for(settings_for(harness_settings, indexed, embedding=embedding)) as client:
        lexical = client.get("/search", params={**query, "size": 50}).json()["hits"]
        semantic = client.get("/semantic", params={**query, "k": 50}).json()["hits"]
        hybrid = client.get("/hybrid", params={**query, "k": 10}).json()["hits"]
    expected: dict[str, float] = {}
    best: dict[str, int] = {}
    for ranking in (lexical, semantic):
        for rank, hit in enumerate(ranking, start=1):
            expected[hit["url"]] = expected.get(hit["url"], 0.0) + 1 / (60 + rank)
            best[hit["url"]] = min(best.get(hit["url"], rank), rank)
    top = sorted(expected.items(), key=lambda item: (-item[1], best[item[0]], item[0]))[:10]
    assert [hit["url"] for hit in hybrid] == [url for url, _ in top]
    assert [hit["score"] for hit in hybrid] == pytest.approx([score for _, score in top])
    # meaning lifts Filler 7 (its vector is the query's, its title is not): higher in hybrid than in BM25
    position = {
        name: [hit["title"] for hit in ranking].index("Filler 7")
        for name, ranking in [("bm25", lexical), ("hybrid", hybrid)]
    }
    assert semantic[0]["title"] == "Filler 7"
    assert position["hybrid"] < position["bm25"]


def test_without_embedding_service_bm25_still_works(harness_settings: SettingsModel, indexed: str) -> None:
    with client_for(settings_for(harness_settings, indexed)) as client:  # nobody listens on the embedding address
        ready = client.get("/ready")
        search = client.get("/search", params={"q": "distributed systems"})
        semantic = client.get("/semantic", params={"q": "distributed systems"})
        hybrid = client.get("/hybrid", params={"q": "distributed systems"})
    assert ready.status_code == 503
    assert ready.json()["checks"]["embedding"].startswith("not ready")
    assert search.status_code == 200
    # UNAVAILABLE -> 503; on Windows a refused connection may outlast the deadline -> 504
    assert semantic.status_code in {503, 504}
    assert semantic.json()["error"]["code"] in {"embedding_unavailable", "embedding_timeout"}
    assert hybrid.status_code in {503, 504}


def test_suggest_finds_titles_by_prefix_and_fixes_a_misspelling(harness_settings: SettingsModel, indexed: str) -> None:
    """go 6 (D-go6-15 A): title prefix while typing; "did you mean" only when no title matches."""
    with client_for(settings_for(harness_settings, indexed)) as client:
        typing = client.get("/suggest", params={"q": "distributed sys"}).json()
        word = client.get("/suggest", params={"q": "fill", "size": 3}).json()
        misspelled = client.get("/suggest", params={"q": "distribted"}).json()
        correct = client.get("/suggest", params={"q": "zzzz"}).json()
    assert [a["title"] for a in typing["articles"]] == ["Distributed Systems"]
    assert typing["did_you_mean"] is None
    assert len(word["articles"]) == 3
    assert all(a["title"].startswith("Filler") for a in word["articles"])
    assert misspelled["articles"] == []
    assert misspelled["did_you_mean"] == "distributed"
    assert correct == {"articles": [], "did_you_mean": None}  # nothing close enough in the index

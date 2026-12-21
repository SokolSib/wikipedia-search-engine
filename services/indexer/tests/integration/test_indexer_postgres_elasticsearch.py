"""The service assembled by ``host.container`` against real PostgreSQL and Elasticsearch.

Acceptance criteria of the assignment: the index is created by itself (AC-1), via the Bulk API (AC-2), title and clean
body (AC-3, AC-4), url stored (AC-5), a rerun works (AC-6); plus: only the fields of the contract (AC-7), bulk errors
are not lost (AC-8). Every test uses its own alias ``test_<hex>_wiki_pages`` and deletes its indices.
"""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator, Iterator
from pathlib import Path

import psycopg
import pytest
from elasticsearch import AsyncElasticsearch, Elasticsearch
from fakes import html
from wse_common.db import make_conninfo
from wse_contracts.index_schema import SCHEMA_VERSION, IndexOptions
from wse_indexer.domain.errors import AliasSwitchRejectedError, AliasTakenError, IndexBuildError, IndexerBusyError
from wse_indexer.domain.page import IndexDocument
from wse_indexer.domain.report import IndexReport
from wse_indexer.host.container import build_container
from wse_indexer.host.settings import SERVICE_NAME, IndexerSettings
from wse_indexer.integration.elasticsearch.search_index import BulkOptions, EsSearchIndex
from wse_pages_migrations.discovery import discover
from wse_pages_migrations.runner import MigrationRunner
from wse_settings import SettingsModel, load_settings
from wse_settings.sections import PostgresSettings

CONFIG_DIR = Path(__file__).parents[4] / "config"
ARTICLE = (
    "<html><head><style>body{}</style><script>var x;</script></head><body><nav>Main menu</nav>"
    '<h1 id="firstHeading"><span class="mw-page-title-main">Elasticsearch</span></h1>'
    '<div id="mw-content-text"><style>.hatnote{}</style>'
    "<p>\n\nElasticsearch is a search engine based on Apache Lucene.\n\n</p><script>track()</script></div>"
    "<footer>Privacy policy</footer></body></html>"
)


@pytest.fixture
def alias() -> str:
    return f"test_{uuid.uuid4().hex[:10]}_wiki_pages"


@pytest.fixture
def es_sync(harness_settings: SettingsModel, alias: str) -> Iterator[Elasticsearch]:
    client = Elasticsearch(harness_settings.elasticsearch.url)  # type: ignore[attr-defined]
    try:
        yield client
    finally:
        # Wildcard deletes are refused (action.destructive_requires_name): resolve the names first.
        names = list(client.indices.get(index=f"{alias}*", allow_no_indices=True).body)
        if names:
            client.indices.delete(index=",".join(names))
        client.close()


@pytest.fixture
async def settings(pg_database: PostgresSettings, harness_settings: SettingsModel, alias: str) -> IndexerSettings:
    await MigrationRunner(make_conninfo(pg_database, application_name="wse-tests"), discover(), lock_timeout_s=5).up()
    base = load_settings(SERVICE_NAME, IndexerSettings, config_dir=CONFIG_DIR).settings
    return base.model_copy(
        update={
            "postgres": pg_database,
            "elasticsearch": harness_settings.elasticsearch,  # type: ignore[attr-defined]
            "index": base.index.model_copy(update={"alias": alias}),
            "bulk": base.bulk.model_copy(update={"batch_docs": 2}),
        }
    )


def seed(settings: IndexerSettings, rows: list[tuple[str, str | None, str, int]]) -> None:
    with psycopg.connect(make_conninfo(settings.postgres, application_name="wse-tests")) as conn:
        for url, title, page_html, status in rows:
            conn.execute(
                "INSERT INTO pages (url, title, html, status, created_at) VALUES (%s, %s, %s, %s, now())",
                (url, title, page_html, status),
            )


def corpus(settings: IndexerSettings) -> None:
    seed(
        settings,
        [
            ("https://en.wikipedia.org/wiki/Elasticsearch", "Elasticsearch", ARTICLE, 200),
            *[
                (f"https://en.wikipedia.org/wiki/P{i}", f"P{i}", html(f"P{i}", f"Body {i} about search."), 200)
                for i in range(2, 6)
            ],
            ("https://en.wikipedia.org/wiki/Broken", "Broken", html("Broken", "Not indexed."), 500),
        ],
    )


async def run(settings: IndexerSettings) -> IndexReport:
    async with build_container(settings) as container:
        return await container.indexer.run()


async def test_index_is_created_and_filled_through_bulk(settings: IndexerSettings, es_sync: Elasticsearch) -> None:
    corpus(settings)
    alias = settings.index.alias

    report = await run(settings)

    assert report.index == f"{alias}_v1" and report.switched
    assert (report.read, report.indexed, report.bulk_requests) == (5, 5, 3)  # status 500 is not read; 2 + 2 + 1
    assert list(es_sync.indices.get_alias(name=alias).body) == [f"{alias}_v1"]
    mapping = es_sync.indices.get_mapping(index=alias).body[f"{alias}_v1"]["mappings"]
    assert {k: v["type"] for k, v in mapping["properties"].items()} == {
        "id": "long",
        "url": "keyword",
        "title": "text",
        "body": "text",
    }
    assert mapping["dynamic"] == "strict"
    settings_body = es_sync.indices.get_settings(index=alias).body[f"{alias}_v1"]["settings"]["index"]
    assert settings_body["refresh_interval"] == "1s" and settings_body["number_of_replicas"] == "0"
    assert es_sync.cluster.health(index=alias).body["status"] == "green"
    assert es_sync.count(index=alias).body["count"] == 5


async def test_document_has_exactly_the_fields_of_the_assignment(
    settings: IndexerSettings, es_sync: Elasticsearch
) -> None:
    corpus(settings)
    await run(settings)

    hit = es_sync.search(
        index=settings.index.alias, query={"term": {"url": "https://en.wikipedia.org/wiki/Elasticsearch"}}
    )
    (doc,) = hit.body["hits"]["hits"]

    assert doc["_source"] == {
        "id": int(doc["_id"]),
        "url": "https://en.wikipedia.org/wiki/Elasticsearch",
        "title": "Elasticsearch",
        "body": "Elasticsearch is a search engine based on Apache Lucene.",
    }


async def test_title_and_body_are_searchable(settings: IndexerSettings, es_sync: Elasticsearch) -> None:
    corpus(settings)
    await run(settings)

    by_title = es_sync.search(index=settings.index.alias, query={"match": {"title": "elasticsearch"}}).body
    by_body = es_sync.search(index=settings.index.alias, query={"match": {"body": "lucene"}}).body

    assert by_title["hits"]["total"]["value"] == by_body["hits"]["total"]["value"] == 1


async def test_rerun_switches_to_a_new_version_without_errors_or_duplicates(
    settings: IndexerSettings, es_sync: Elasticsearch
) -> None:
    corpus(settings)
    alias = settings.index.alias
    await run(settings)
    await run(settings)

    third = await run(settings)

    assert third.index == f"{alias}_v3" and third.previous == [f"{alias}_v2"]
    assert third.deleted_versions == [f"{alias}_v1"]  # index.keep_previous = 1
    assert sorted(es_sync.indices.get(index=f"{alias}_v*").body) == [f"{alias}_v2", f"{alias}_v3"]
    assert list(es_sync.indices.get_alias(name=alias).body) == [f"{alias}_v3"]
    assert es_sync.count(index=alias).body["count"] == 5


async def test_concrete_index_under_the_alias_name_is_not_touched(
    settings: IndexerSettings, es_sync: Elasticsearch
) -> None:
    corpus(settings)
    alias = settings.index.alias
    es_sync.indices.create(index=alias)  # e.g. a manual "PUT wiki_pages" from the assignment

    with pytest.raises(AliasTakenError, match="concrete index"):
        await run(settings)

    assert es_sync.indices.exists(index=alias)
    assert not es_sync.indices.exists(index=f"{alias}_v1")


async def test_second_run_while_the_lock_is_held_fails_fast(settings: IndexerSettings, es_sync: Elasticsearch) -> None:
    corpus(settings)
    with psycopg.connect(make_conninfo(settings.postgres, application_name="wse-tests")) as holder:
        holder.execute("BEGIN")
        holder.execute("SELECT pg_advisory_xact_lock(hashtext('wse-indexer'))")

        with pytest.raises(IndexerBusyError):
            await run(settings)

    assert not es_sync.indices.exists_alias(name=settings.index.alias)


@pytest.fixture
async def es_index(harness_settings: SettingsModel, es_sync: Elasticsearch, alias: str) -> AsyncIterator[EsSearchIndex]:
    client = AsyncElasticsearch(harness_settings.elasticsearch.url)  # type: ignore[attr-defined]
    try:
        yield EsSearchIndex(client, BulkOptions())
    finally:
        await client.close()


async def test_per_document_bulk_errors_are_returned_not_lost(
    es_index: EsSearchIndex, es_sync: Elasticsearch, alias: str
) -> None:
    name = f"{alias}_v1"
    es_sync.indices.create(
        index=name, settings={"number_of_replicas": 0}, mappings={"properties": {"url": {"type": "long"}}}
    )
    documents = [IndexDocument(1, "123", "Ok", "b"), IndexDocument(2, "not-a-number", "Bad", "b")]

    result = await es_index.bulk_index(name, documents)

    assert result.indexed == 1
    (failure,) = result.failures
    assert failure.doc_id == 2 and "status 400" in failure.reason and "document_parsing_exception" in failure.reason


async def test_index_not_ready_in_time_is_a_failed_build(settings: IndexerSettings, es_sync: Elasticsearch) -> None:
    corpus(settings)
    # One replica on a single node never becomes green: health answers 408 "timed_out".
    index = settings.index.model_copy(update={"replicas": 1, "ready_timeout_s": 1})

    with pytest.raises(IndexBuildError, match="did not reach status green"):
        await run(settings.model_copy(update={"index": index}))

    assert not es_sync.indices.exists(index=f"{settings.index.alias}_v1")  # incomplete index deleted


async def test_switch_is_rejected_as_a_whole_when_the_alias_moved(
    es_index: EsSearchIndex, es_sync: Elasticsearch, alias: str
) -> None:
    for name in (f"{alias}_v1", f"{alias}_v2", f"{alias}_manual"):
        es_sync.indices.create(index=name, settings={"number_of_replicas": 0})
    es_sync.indices.put_alias(index=f"{alias}_manual", name=alias)  # moved by hand; the run still expects v1

    with pytest.raises(AliasSwitchRejectedError):
        await es_index.switch_alias(alias, to=f"{alias}_v2", remove_from=[f"{alias}_v1"])

    assert list(es_sync.indices.get_alias(name=alias).body) == [f"{alias}_manual"]  # not on two indices


async def test_schema_version_tells_a_built_index_from_an_auto_created_one(
    es_index: EsSearchIndex, es_sync: Elasticsearch, alias: str
) -> None:
    await es_index.create_index(f"{alias}_v1", IndexOptions(replicas=0), refresh_interval="-1")
    es_sync.index(index=f"{alias}_v2", id="1", document={"title": "x"})  # _bulk into a deleted index does this

    assert await es_index.schema_version(f"{alias}_v1") == SCHEMA_VERSION
    assert await es_index.schema_version(f"{alias}_v2") is None

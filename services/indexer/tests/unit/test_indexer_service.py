"""Run of the indexer on fakes: versions and alias switch, skips, bulk batching, failures leave the alias alone."""

from __future__ import annotations

from dataclasses import replace
from typing import Any

import pytest
from fakes import FakeIndex, FakePages, FakeUow
from wse_contracts.index_schema import IndexOptions
from wse_indexer.business.index.html_extractor import ExtractionRules
from wse_indexer.business.index.indexer_service import IndexerOptions, IndexerService
from wse_indexer.domain.errors import IndexBuildError, IndexerBusyError
from wse_indexer.domain.page import SourcePage
from wse_indexer.domain.report import SkipReason

ALIAS = "wiki_pages"


def options(**changes: Any) -> IndexerOptions:
    base = IndexerOptions(
        alias=ALIAS, index=IndexOptions(), extraction=ExtractionRules(), read_batch_size=3, bulk_batch_docs=2
    )
    return replace(base, **changes)


def service(pages: FakePages, index: FakeIndex, **changes: Any) -> IndexerService:
    return IndexerService(pages=pages, uow=FakeUow(), index=index, options=options(**changes))


def corpus(n: int = 5) -> FakePages:
    pages = FakePages()
    for i in range(1, n + 1):
        pages.add(i, f"Page {i}", f"Body of page {i}.")
    return pages


async def test_first_run_creates_v1_and_points_the_alias_at_it() -> None:
    index = FakeIndex()

    report = await service(corpus(), index).run()

    assert report.index == "wiki_pages_v1" and report.switched and report.previous == []
    assert index.aliases[ALIAS] == ["wiki_pages_v1"]
    doc = index.indices["wiki_pages_v1"][1]
    assert (doc.id, doc.url, doc.title, doc.body) == (
        1,
        "https://en.wikipedia.org/wiki/Page_1",
        "Page 1",
        "Body of page 1.",
    )
    assert report.read == report.indexed == 5


async def test_documents_go_in_bulk_batches_and_pages_are_read_by_keyset() -> None:
    pages, index = corpus(5), FakeIndex()

    report = await service(pages, index).run()

    assert pages.reads == [(0, 3), (3, 3), (5, 3)]  # read.batch_size = 3, the last read is empty
    assert index.bulk_calls == [2, 1, 2]  # bulk.batch_docs = 2 within each read batch
    assert report.bulk_requests == 3


async def test_load_runs_without_refresh_then_restores_it_and_waits_for_status() -> None:
    index = FakeIndex()

    await service(corpus(), index, wait_for_status="yellow").run()

    assert index.bodies["wiki_pages_v1"]["settings"]["refresh_interval"] == "-1"
    assert index.finished == [("wiki_pages_v1", "1s", "yellow")]


async def test_rerun_builds_the_next_version_switches_atomically_and_keeps_one_previous() -> None:
    pages, index = corpus(), FakeIndex()
    for _ in range(3):
        report = await service(pages, index).run()

    assert report.index == "wiki_pages_v3" and report.previous == ["wiki_pages_v2"]
    assert index.aliases[ALIAS] == ["wiki_pages_v3"]
    assert sorted(index.indices) == ["wiki_pages_v2", "wiki_pages_v3"]
    assert report.deleted_versions == ["wiki_pages_v1"]
    assert len(index.indices["wiki_pages_v3"]) == 5  # no duplicates: _id = pages.id


async def test_keep_previous_zero_deletes_every_old_version() -> None:
    pages, index = corpus(), FakeIndex()
    await service(pages, index, keep_previous=0).run()

    report = await service(pages, index, keep_previous=0).run()

    assert sorted(index.indices) == ["wiki_pages_v2"] and report.deleted_versions == ["wiki_pages_v1"]


async def test_version_number_follows_the_highest_existing_one() -> None:
    index = FakeIndex(indices={"wiki_pages_v7": {}, "wiki_pages_old": {}})

    report = await service(corpus(), index).run()

    assert report.index == "wiki_pages_v8"


async def test_failed_documents_delete_the_new_index_and_leave_the_alias() -> None:
    pages, index = corpus(), FakeIndex()
    await service(pages, index).run()
    index.fail_ids = {4}

    with pytest.raises(IndexBuildError, match="1 documents failed"):
        await service(pages, index).run()

    assert index.aliases[ALIAS] == ["wiki_pages_v1"]
    assert sorted(index.indices) == ["wiki_pages_v1"]


async def test_failures_within_the_threshold_still_switch() -> None:
    index = FakeIndex(fail_ids={2})

    report = await service(corpus(), index, max_failed_docs=1).run()

    assert report.switched and report.indexed == 4 and [f.doc_id for f in report.failures] == [2]


async def test_count_mismatch_is_a_failed_build() -> None:
    index = FakeIndex(count_offset=-1)

    with pytest.raises(IndexBuildError, match="holds 4 documents, 5 were indexed"):
        await service(corpus(), index).run()

    assert index.indices == {} and ALIAS not in index.aliases


async def test_second_concurrent_run_stops_before_touching_the_index() -> None:
    pages, index = corpus(), FakeIndex()
    pages.locked = True

    with pytest.raises(IndexerBusyError):
        await service(pages, index).run()

    assert index.indices == {}


async def test_pages_without_body_or_title_are_skipped_with_a_reason() -> None:
    pages = corpus(2)
    pages.pages += [
        SourcePage(3, "u3", "No container", "<html><body><h1 id='firstHeading'>X</h1></body></html>"),
        SourcePage(4, "u4", "Empty", "<h1 id='firstHeading'>Y</h1><div id='mw-content-text'><style>a{}</style></div>"),
        SourcePage(5, "u5", None, "<div id='mw-content-text'><p>Body without any title.</p></div>"),
    ]
    index = FakeIndex()

    report = await service(pages, index).run()

    assert report.indexed == 2 and report.read == 5
    assert dict(report.skipped) == {SkipReason.NO_CONTENT: 1, SkipReason.EMPTY_BODY: 1, SkipReason.NO_TITLE: 1}
    assert report.summary()["skipped"] == {"empty_body": 1, "no_content": 1, "no_title": 1}


async def test_title_falls_back_to_pages_title_and_mismatches_are_counted() -> None:
    pages = FakePages().add(1, "Elasticsearch", "Text.", stored_title="Elasticsearch (software)")
    pages.pages.append(SourcePage(2, "u2", "Stored title", "<div id='mw-content-text'><p>Body.</p></div>"))
    index = FakeIndex()

    report = await service(pages, index).run()

    assert index.indices["wiki_pages_v1"][1].title == "Elasticsearch"  # h1 wins
    assert index.indices["wiki_pages_v1"][2].title == "Stored title"  # no h1 -> pages.title
    assert report.title_mismatches == 1


async def test_empty_table_does_not_replace_the_serving_index() -> None:
    index = FakeIndex()
    await service(corpus(), index).run()

    with pytest.raises(IndexBuildError, match="no documents were indexed"):
        await service(FakePages(), index).run()

    assert index.aliases[ALIAS] == ["wiki_pages_v1"] and sorted(index.indices) == ["wiki_pages_v1"]


async def test_bulk_failures_stop_the_load_at_the_first_bad_chunk() -> None:
    index = FakeIndex(fail_ids={1})

    with pytest.raises(IndexBuildError):
        await service(corpus(5), index).run()

    assert index.bulk_calls == [2]  # the remaining chunks are not sent to a failing cluster


async def test_retention_keeps_the_previously_served_version_not_a_newer_leftover() -> None:
    pages, index = corpus(), FakeIndex()
    await service(pages, index).run()
    await service(pages, index).run()  # alias -> v2
    index.indices["wiki_pages_v3"] = {}  # leftover of a crashed run, never served

    report = await service(pages, index).run()

    assert report.index == "wiki_pages_v4" and report.previous == ["wiki_pages_v2"]
    assert sorted(index.indices) == ["wiki_pages_v2", "wiki_pages_v4"]
    assert sorted(report.deleted_versions) == ["wiki_pages_v1", "wiki_pages_v3"]


async def test_failed_cleanup_after_the_switch_is_only_a_warning() -> None:
    pages, index = corpus(), FakeIndex()
    await service(pages, index, keep_previous=0).run()
    index.fail_delete = True

    report = await service(pages, index, keep_previous=0).run()

    assert report.switched and index.aliases[ALIAS] == ["wiki_pages_v2"] and report.deleted_versions == []

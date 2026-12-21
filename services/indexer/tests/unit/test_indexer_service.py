"""Прогон индексатора на фейках: версии и смена alias, пропуски, порции bulk, при сбоях alias не трогается."""

from __future__ import annotations

import asyncio
from dataclasses import replace
from typing import Any

import pytest
from embedding_server_fakes import fake_vector
from fakes import FakeEmbedder, FakeIndex, FakePages, FakeUow
from wse_contracts.index_schema import IndexOptions
from wse_indexer.business.index.embedding_text import EmbeddingTextRules, TextSource
from wse_indexer.business.index.html_extractor import ExtractionRules
from wse_indexer.business.index.indexer_service import IndexerOptions, WikiIndexerService
from wse_indexer.domain.errors import (
    AliasSwitchRejectedError,
    AliasTakenError,
    EmbeddingError,
    EmbeddingUnavailableError,
    IndexBuildError,
    IndexerBusyError,
    SearchIndexUnavailableError,
)
from wse_indexer.domain.page import SourcePage
from wse_indexer.domain.report import IndexReport, SkipReason

ALIAS = "wiki_pages"


def options(**changes: Any) -> IndexerOptions:
    base = IndexerOptions(
        alias=ALIAS, index=IndexOptions(), extraction=ExtractionRules(), read_batch_size=3, bulk_batch_docs=2
    )
    return replace(base, **changes)


def service(
    pages: FakePages, index: FakeIndex, embedder: FakeEmbedder | None = None, **changes: Any
) -> WikiIndexerService:
    return WikiIndexerService(
        pages=pages, uow=FakeUow(), index=index, embedder=embedder or FakeEmbedder(), options=options(**changes)
    )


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
    assert doc.embedding == fake_vector("Page 1. Body of page 1.")  # title + lead (D-go4-1 B)


async def test_documents_go_in_bulk_batches_and_pages_are_read_by_keyset() -> None:
    pages, index = corpus(5), FakeIndex()

    report = await service(pages, index).run()

    assert pages.reads == [(0, 3), (3, 3), (5, 3)]  # read.batch_size = 3, последнее чтение пустое
    assert index.bulk_calls == [2, 1, 2]  # bulk.batch_docs = 2 внутри каждой порции чтения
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
    assert len(index.indices["wiki_pages_v3"]) == 5  # без дублей: _id = pages.id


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

    assert index.indices["wiki_pages_v1"][1].title == "Elasticsearch"  # h1 побеждает
    assert index.indices["wiki_pages_v1"][2].title == "Stored title"  # нет h1 -> pages.title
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

    assert index.bulk_calls == [2]  # оставшиеся порции не отправляются в падающий кластер


async def test_retention_keeps_the_previously_served_version_not_a_newer_leftover() -> None:
    pages, index = corpus(), FakeIndex()
    await service(pages, index).run()
    await service(pages, index).run()  # alias -> v2
    index.indices["wiki_pages_v3"] = {}  # остаток упавшего прогона, никогда не работал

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


async def test_cancellation_during_the_load_deletes_the_new_index() -> None:
    pages, index = corpus(), FakeIndex()
    await service(pages, index).run()
    index.bulk_error = asyncio.CancelledError()  # Ctrl+C / SIGTERM отменяет задачу прогона посреди загрузки

    with pytest.raises(asyncio.CancelledError):
        await service(pages, index).run()

    assert sorted(index.indices) == ["wiki_pages_v1"] and index.aliases[ALIAS] == ["wiki_pages_v1"]


async def test_alias_name_taken_by_an_index_stops_before_creating_anything() -> None:
    index = FakeIndex(concrete={ALIAS})

    with pytest.raises(AliasTakenError):
        await service(corpus(), index).run()

    assert index.indices == {}


async def test_rejected_switch_deletes_the_new_index_and_leaves_the_alias() -> None:
    pages, index = corpus(), FakeIndex()
    await service(pages, index).run()
    real_switch = index.switch_alias

    async def alias_moved_by_hand_during_the_run(alias: str, *, to: str, remove_from: Any) -> None:
        index.indices["manual"] = {}
        index.aliases[ALIAS] = ["manual"]
        await real_switch(alias, to=to, remove_from=remove_from)

    index.switch_alias = alias_moved_by_hand_during_the_run  # type: ignore[method-assign]
    with pytest.raises(AliasSwitchRejectedError):
        await service(pages, index).run()

    assert index.aliases[ALIAS] == ["manual"]  # никогда не на двух индексах
    assert "wiki_pages_v2" not in index.indices


async def test_switch_with_unknown_outcome_keeps_the_new_index() -> None:
    index = FakeIndex(switch_error=SearchIndexUnavailableError("read timed out"))

    with pytest.raises(SearchIndexUnavailableError):
        await service(corpus(), index).run()

    assert "wiki_pages_v1" in index.indices  # запрос мог быть применён: никогда не удаляем то, что может работать


async def test_cancellation_during_the_switch_keeps_the_new_index_and_says_the_outcome_is_unknown() -> None:
    index = FakeIndex(switch_error=asyncio.CancelledError())
    report = IndexReport(alias=ALIAS)

    with pytest.raises(asyncio.CancelledError):
        await service(corpus(), index).run(report)

    assert report.switch_sent and not report.switched  # CLI пишет в лог "outcome unknown, check GET _alias/..."
    assert "wiki_pages_v1" in index.indices  # запрос мог быть применён


async def test_commit_failure_deletes_the_verified_index_before_any_switch() -> None:
    uow, index = FakeUow(commit_error=OSError("connection lost")), FakeIndex()
    indexer = WikiIndexerService(pages=corpus(), uow=uow, index=index, embedder=FakeEmbedder(), options=options())

    with pytest.raises(OSError, match="connection lost"):
        await indexer.run()

    assert index.indices == {} and ALIAS not in index.aliases


async def test_index_without_the_schema_is_not_switched_to() -> None:
    index = FakeIndex(schema={"wiki_pages_v1": None})  # удалён посреди загрузки и автосоздан через _bulk

    with pytest.raises(IndexBuildError, match="schema version None"):
        await service(corpus(), index).run()

    assert index.indices == {} and ALIAS not in index.aliases


async def test_cleanup_never_deletes_a_version_newer_than_the_new_one() -> None:
    pages, index = corpus(), FakeIndex()
    await service(pages, index, keep_previous=0).run()
    indexer = service(pages, index, keep_previous=0)
    real_switch = index.switch_alias

    async def switch_while_another_run_builds_v3(alias: str, *, to: str, remove_from: Any) -> None:
        index.indices["wiki_pages_v3"] = {}
        await real_switch(alias, to=to, remove_from=remove_from)

    index.switch_alias = switch_while_another_run_builds_v3  # type: ignore[method-assign]
    report = await indexer.run()

    assert report.deleted_versions == ["wiki_pages_v1"] and "wiki_pages_v3" in index.indices


async def test_report_passed_in_is_filled_even_when_the_run_fails() -> None:
    index = FakeIndex(fail_ids={1})
    report = IndexReport(alias=ALIAS)

    with pytest.raises(IndexBuildError):
        await service(corpus(), index).run(report)

    assert report.index == "wiki_pages_v1" and not report.switched and report.read == 3


# ---------------------------------------------------------------- go 4: векторы от embedding-service


async def test_every_document_gets_the_vector_of_its_title_and_lead() -> None:
    index, embedder = FakeIndex(), FakeEmbedder()

    report = await service(corpus(5), index, embedder).run()

    docs = index.indices[report.index]
    assert all(len(doc.embedding) == 384 for doc in docs.values())
    assert sorted(embedder.texts) == sorted(f"Page {i}. Body of page {i}." for i in range(1, 6))
    assert (report.embedded, report.embedded_from_body) == (5, 0)
    assert report.summary()["embedded"] == 5


async def test_body_source_and_text_limit_come_from_the_options() -> None:
    pages = FakePages().add(1, "Lucene", "Apache Lucene is a search library written in Java.")
    embedder = FakeEmbedder()

    await service(
        pages, FakeIndex(), embedder, embedding_text=EmbeddingTextRules(source=TextSource.BODY, max_chars=20)
    ).run()

    assert embedder.texts == ["Lucene. Apache"]  # обрезано по границе слова в пределах 20 символов


async def test_calls_in_flight_are_limited_by_the_concurrency() -> None:
    embedder = FakeEmbedder()

    await service(corpus(9), FakeIndex(), embedder, read_batch_size=9, embedding_concurrency=2).run()

    assert embedder.max_in_flight == 2


@pytest.mark.parametrize(
    "error",
    [EmbeddingUnavailableError("embedding-service: DEADLINE_EXCEEDED"), EmbeddingError("INVALID_ARGUMENT: empty")],
)
async def test_a_missing_vector_fails_the_run_and_keeps_the_alias(error: Exception) -> None:
    index = FakeIndex()
    await service(corpus(), index).run()  # v1 в работе
    embedder = FakeEmbedder(error=error, fail_texts={"page 4"})

    with pytest.raises(type(error), match=str(error)):
        await service(corpus(), index, embedder).run()

    assert index.aliases[ALIAS] == ["wiki_pages_v1"]
    assert "wiki_pages_v2" not in index.indices  # D-go4-6 A: никакого индекса с документами без векторов


async def test_an_unexpected_embedding_failure_is_an_indexer_error() -> None:
    # Баг или ошибка неверного использования клиента (не IndexerError) всё равно должны закончиться exit code 1
    # с сообщением, а не traceback.
    index = FakeIndex()
    await service(corpus(), index).run()

    with pytest.raises(EmbeddingError, match="embedding failed: RuntimeError"):
        await service(corpus(), index, FakeEmbedder(error=RuntimeError("boom"), fail_texts={"page 4"})).run()

    assert index.aliases[ALIAS] == ["wiki_pages_v1"]


async def test_vector_of_the_wrong_size_fails_the_run() -> None:
    with pytest.raises(EmbeddingError, match="vector of 8 values, the index expects 384"):
        await service(corpus(), FakeIndex(), FakeEmbedder(dims=8)).run()


async def test_reindex_embeds_the_same_text_again() -> None:
    """Повторный прогон шлёт модели тот же текст на страницу (title + lead). Фейковый embedder — чистая функция
    текста, поэтому равные векторы здесь доказывают равный вход, а не детерминированность настоящей модели."""
    index = FakeIndex()
    first = await service(corpus(), index).run()
    second = await service(corpus(), index).run()  # keep_previous = 1: v1 остаётся для сравнения

    old, new = index.indices[first.index], index.indices[second.index]
    assert {i: doc.embedding for i, doc in new.items()} == {i: doc.embedding for i, doc in old.items()}

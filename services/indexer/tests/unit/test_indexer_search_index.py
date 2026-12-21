"""Смена alias в ``EsSearchIndex`` на клиенте-заглушке: какой запрос он шлёт и как читается каждый ответ.
Тот же запрос против настоящего Elasticsearch: ``tests/integration/test_indexer_postgres_elasticsearch.py``."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any, cast

import pytest
from elastic_transport import ApiResponseMeta, HttpHeaders, NodeConfig
from elasticsearch import ApiError, AsyncElasticsearch
from wse_common.db import SqlScriptReader
from wse_indexer.domain.errors import AliasSwitchRejectedError, SearchIndexUnavailableError
from wse_indexer.integration.elasticsearch.search_index import BulkOptions, EsSearchIndex

ALIAS = "wiki_pages"
# Что отвечает Elasticsearch 9, когда sweep не находит alias для снятия (проверено на 9.6): применено, "errors": true.
SWEEP_MISSED: dict[str, Any] = {
    "action": {"type": "remove", "indices": ["wiki_pages_v1"], "aliases": [ALIAS]},
    "status": 404,
}
ADDED: dict[str, Any] = {"action": {"type": "add", "indices": ["wiki_pages_v1"], "aliases": [ALIAS]}, "status": 200}
FIRST_SWITCH: dict[str, Any] = {"acknowledged": True, "errors": True, "action_results": [SWEEP_MISSED, ADDED]}


class StubIndices:
    def __init__(self, answer: dict[str, Any] | BaseException) -> None:
        self.answer = answer
        self.actions: list[dict[str, Any]] = []

    async def update_aliases(self, *, actions: list[dict[str, Any]]) -> SimpleNamespace:
        self.actions = actions
        if isinstance(self.answer, BaseException):
            raise self.answer
        return SimpleNamespace(body=self.answer)


def es_index(answer: dict[str, Any] | BaseException) -> tuple[EsSearchIndex, StubIndices]:
    indices = StubIndices(answer)
    client = cast(AsyncElasticsearch, SimpleNamespace(indices=indices))
    return EsSearchIndex(client, BulkOptions()), indices


def api_error(status: int) -> ApiError:
    meta = ApiResponseMeta(
        status=status, http_version="1.1", headers=HttpHeaders(), duration=0.0, node=NodeConfig("http", "es", 9200)
    )
    return ApiError("alias switch failed", meta=meta, body={})


async def test_switch_removes_before_the_add_and_sweeps_every_version() -> None:
    index, stub = es_index({"acknowledged": True, "errors": False})

    await index.switch_alias(ALIAS, to="wiki_pages_v3", remove_from=["wiki_pages_v2"])

    assert stub.actions == [
        {"remove": {"index": "wiki_pages_v2", "alias": ALIAS, "must_exist": True}},  # уже перенесён -> отклонено
        {"remove": {"index": "wiki_pages_v*", "alias": ALIAS, "must_exist": False}},  # add первого прогона в гонке
        {"add": {"index": "wiki_pages_v3", "alias": ALIAS}},
    ]


async def test_first_switch_with_nothing_to_sweep_is_a_success() -> None:
    index, _ = es_index(FIRST_SWITCH)

    await index.switch_alias(ALIAS, to="wiki_pages_v1", remove_from=[])


async def test_any_other_reported_error_has_an_unknown_outcome() -> None:
    body = {**FIRST_SWITCH, "action_results": [SWEEP_MISSED, {"action": {"type": "add"}, "status": 400}]}
    index, _ = es_index(body)

    with pytest.raises(SearchIndexUnavailableError, match="reported errors"):
        await index.switch_alias(ALIAS, to="wiki_pages_v1", remove_from=[])


@pytest.mark.parametrize("status", [400, 404])
async def test_a_4xx_answer_is_a_rejected_switch(status: int) -> None:
    index, _ = es_index(api_error(status))

    with pytest.raises(AliasSwitchRejectedError):
        await index.switch_alias(ALIAS, to="wiki_pages_v2", remove_from=["wiki_pages_v1"])


@pytest.mark.parametrize("status", [500, 503])
async def test_a_5xx_answer_may_have_been_applied(status: int) -> None:
    # Вызывающий удаляет новый индекс только при AliasSwitchRejectedError: после 5xx он может уже работать.
    index, _ = es_index(api_error(status))

    with pytest.raises(SearchIndexUnavailableError, match="unknown outcome"):
        await index.switch_alias(ALIAS, to="wiki_pages_v2", remove_from=["wiki_pages_v1"])


def test_pages_are_read_with_any_2xx_status() -> None:
    # Краулер сохраняет любой ответ 2xx; индексатор не должен отбрасывать 203, который краулер сохранил.
    sql = SqlScriptReader("wse_indexer.data_access.postgres").read("reading/read_pages_batch.sql").text

    assert "status BETWEEN 200 AND 299" in sql and "status = 200" not in sql

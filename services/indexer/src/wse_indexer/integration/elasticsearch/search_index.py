"""``SearchIndex`` on Elasticsearch 9 (``AsyncElasticsearch``, one client per run, created in ``host``).

Bulk: ``helpers.async_streaming_bulk`` — the client's recommended path (Context7): it splits by ``max_chunk_bytes``,
retries only HTTP 429 with exponential backoff (back-pressure of Elasticsearch; a document with a fixed ``_id`` is
idempotent), and with ``raise_on_error=False`` returns every per-document failure instead of losing it silently.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, replace
from http import HTTPStatus
from typing import Any

from elasticsearch import ApiError, AsyncElasticsearch, NotFoundError, TransportError
from elasticsearch.helpers import async_streaming_bulk
from wse_contracts.index_schema import IndexOptions, build_index_body

from wse_indexer.domain.errors import (
    AliasSwitchRejectedError,
    AliasTakenError,
    IndexBuildError,
    SearchIndexUnavailableError,
)
from wse_indexer.domain.page import BulkFailure, BulkResult, IndexDocument

_SUCCESS = range(200, 300)
_CLIENT_ERROR = range(400, 500)


@dataclass(frozen=True, slots=True)
class BulkOptions:
    max_bytes: int = 10 * 1024 * 1024
    max_retries: int = 3
    initial_backoff_s: float = 2.0
    max_backoff_s: float = 60.0
    ready_timeout_s: int = 30
    request_timeout_s: float = 60.0  # _bulk, settings and refresh: heavier than the common elasticsearch timeout


class EsSearchIndex:
    def __init__(self, client: AsyncElasticsearch, options: BulkOptions) -> None:
        self._es = client
        self._options = options

    async def ping(self) -> str:
        """Warmup: the cluster answers; returns its version."""
        try:
            info = await self._es.info()
        except (TransportError, ApiError) as exc:
            raise SearchIndexUnavailableError(f"Elasticsearch is unreachable: {exc}") from exc
        return str(info["version"]["number"])

    async def alias_targets(self, alias: str) -> list[str]:
        try:
            if await self._es.indices.exists(index=alias, expand_wildcards="none") and not (
                await self._es.indices.exists_alias(name=alias)
            ):
                raise AliasTakenError(
                    f"'{alias}' is a concrete index, not an alias: move its data or delete it, then run again"
                )
            response = await self._es.indices.get_alias(name=alias)
        except NotFoundError:
            return []
        except (TransportError, ApiError) as exc:
            raise SearchIndexUnavailableError(f"cannot read alias {alias}: {exc}") from exc
        return list(response.body)

    async def list_indices(self, pattern: str) -> list[str]:
        try:
            response = await self._es.indices.get(index=pattern, expand_wildcards="open,closed", allow_no_indices=True)
        except (TransportError, ApiError) as exc:
            raise SearchIndexUnavailableError(f"cannot list indices {pattern}: {exc}") from exc
        return list(response.body)

    async def create_index(self, name: str, options: IndexOptions, *, refresh_interval: str) -> None:
        body = build_index_body(replace(options, refresh_interval=refresh_interval))
        try:
            await self._es.indices.create(index=name, settings=body["settings"], mappings=body["mappings"])
        except (TransportError, ApiError) as exc:
            raise SearchIndexUnavailableError(f"cannot create index {name}: {exc}") from exc

    async def schema_version(self, name: str) -> int | None:
        try:
            response = await self._es.indices.get_mapping(index=name)
        except (TransportError, ApiError) as exc:
            raise SearchIndexUnavailableError(f"cannot read mapping of {name}: {exc}") from exc
        meta = response.body.get(name, {}).get("mappings", {}).get("_meta", {})
        version = meta.get("schema_version")
        return int(version) if version is not None else None

    async def bulk_index(self, name: str, documents: Sequence[IndexDocument]) -> BulkResult:
        actions = [
            {
                "_op_type": "index",
                "_index": name,
                "_id": str(doc.id),
                "_source": {
                    "id": doc.id,
                    "url": doc.url,
                    "title": doc.title,
                    "body": doc.body,
                    "embedding": list(doc.embedding),
                },
            }
            for doc in documents
        ]
        indexed = 0
        failures: list[BulkFailure] = []
        try:
            async for ok, item in async_streaming_bulk(
                self._es.options(request_timeout=self._options.request_timeout_s),
                actions,
                chunk_size=max(len(actions), 1),
                max_chunk_bytes=self._options.max_bytes,
                raise_on_error=False,
                raise_on_exception=False,
                max_retries=self._options.max_retries,
                initial_backoff=self._options.initial_backoff_s,
                max_backoff=self._options.max_backoff_s,
            ):
                if ok:
                    indexed += 1
                else:
                    failures.append(_failure(item))
        except (TransportError, ApiError) as exc:
            raise SearchIndexUnavailableError(f"bulk request to {name} failed: {exc}") from exc
        return BulkResult(indexed=indexed, failures=tuple(failures))

    async def finish_load(self, name: str, *, refresh_interval: str, wait_for_status: str) -> None:
        try:
            heavy = self._es.options(request_timeout=self._options.request_timeout_s)
            await heavy.indices.put_settings(index=name, settings={"index": {"refresh_interval": refresh_interval}})
            await heavy.indices.refresh(index=name)
            timeout = self._options.ready_timeout_s
            # On timeout _cluster/health answers 408 with "timed_out": true — read it instead of raising.
            health = await self._es.options(request_timeout=timeout + 5, ignore_status=408).cluster.health(
                index=name, wait_for_status=wait_for_status, timeout=f"{timeout}s"
            )
        except (TransportError, ApiError) as exc:
            raise SearchIndexUnavailableError(f"cannot finish loading {name}: {exc}") from exc
        if health.body.get("timed_out"):
            raise IndexBuildError(f"{name} did not reach status {wait_for_status} in {timeout}s: {health['status']}")

    async def count(self, name: str) -> int:
        try:
            response = await self._es.count(index=name)
        except (TransportError, ApiError) as exc:
            raise SearchIndexUnavailableError(f"cannot count {name}: {exc}") from exc
        return int(response["count"])

    async def switch_alias(self, alias: str, *, to: str, remove_from: Sequence[str]) -> None:
        # One atomic request, every remove before the add:
        # 1. remove with must_exist from each index the run saw: without it ES applies the "add" and reports a missing
        #    "remove" only in "errors" (HTTP 200), leaving the alias on two indices; with it a concurrent change
        #    rejects the whole request and nothing changes.
        # 2. remove from every "<alias>_v*" with must_exist false (sweep): the advisory lock is released at commit,
        #    before the switch, so two runs that both saw no alias (two first runs) would each only "add" and leave the
        #    alias on two versions (duplicate hits). The sweep keeps the alias on exactly one index whatever the runs
        #    saw. Chosen over switching inside the locked transaction: the guarantee lives in the atomic request
        #    itself and does not depend on the PostgreSQL session (a dropped connection releases the lock silently).
        #    When the sweep finds nothing, ES still applies the request and reports it as a 404 in "action_results".
        actions: list[dict[str, Any]] = [
            {"remove": {"index": old, "alias": alias, "must_exist": True}} for old in remove_from
        ]
        actions.append({"remove": {"index": f"{alias}_v*", "alias": alias, "must_exist": False}})
        actions.append({"add": {"index": to, "alias": alias}})
        try:
            response = await self._es.indices.update_aliases(actions=actions)
        except ApiError as exc:
            if exc.status_code in _CLIENT_ERROR:  # 4xx: rejected: the atomic request was not applied
                raise AliasSwitchRejectedError(f"alias {alias} was not switched to {to}: {exc}") from exc
            # 5xx: the cluster may have applied it before failing (e.g. the master acked late) — never delete
            raise SearchIndexUnavailableError(f"switch of alias {alias} to {to} has unknown outcome: {exc}") from exc
        except TransportError as exc:  # no answer: it may or may not have been applied
            raise SearchIndexUnavailableError(f"switch of alias {alias} to {to} has unknown outcome: {exc}") from exc
        if response.body.get("errors") and not _only_sweep_missed(response.body):
            raise SearchIndexUnavailableError(f"alias {alias} switch reported errors: {response.body}")

    async def delete_index(self, name: str) -> None:
        try:
            await self._es.indices.delete(index=name, ignore_unavailable=True)
        except (TransportError, ApiError) as exc:
            raise SearchIndexUnavailableError(f"cannot delete index {name}: {exc}") from exc


def _only_sweep_missed(body: dict[str, Any]) -> bool:
    """``errors: true`` of a switch is expected only when the sweep found no alias to remove: a "remove" with 404.
    A must_exist remove cannot end here (it rejects the whole request), so any other failed action is unexpected."""
    results = body.get("action_results") or []
    failed = [r for r in results if r.get("status") not in _SUCCESS]
    return bool(results) and all(
        r.get("status") == HTTPStatus.NOT_FOUND and r.get("action", {}).get("type") == "remove" for r in failed
    )


def _failure(item: dict[str, Any]) -> BulkFailure:
    """``{"index": {"_id": "7", "status": 400, "error": {"type": ..., "reason": ...}}}`` -> id and a short reason."""
    result: dict[str, Any] = next(iter(item.values()), {}) if item else {}
    error = result.get("error") or result.get("exception") or "unknown error"
    reason = f"{error.get('type')}: {error.get('reason')}" if isinstance(error, dict) else str(error)
    return BulkFailure(doc_id=int(result.get("_id") or 0), reason=f"status {result.get('status')}: {reason}")

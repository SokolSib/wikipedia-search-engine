"""In-memory implementations of the indexer protocols (architecture.md §5: fakes instead of mocks)."""

from __future__ import annotations

import asyncio
import hashlib
from collections.abc import AsyncIterator, Sequence
from contextlib import asynccontextmanager
from dataclasses import dataclass, field, replace
from fnmatch import fnmatch
from typing import Any

import grpc
from wse_contracts.embedding import SERVICE_NAME, EmbedRequest, EmbedResponse
from wse_contracts.index_schema import EMBEDDING_DIMS, SCHEMA_VERSION, IndexOptions, build_index_body
from wse_indexer.domain.errors import AliasSwitchRejectedError, AliasTakenError, SearchIndexUnavailableError
from wse_indexer.domain.page import BulkFailure, BulkResult, IndexDocument, SourcePage


def html(title: str, body: str) -> str:
    return f'<html><body><h1 id="firstHeading">{title}</h1><div id="mw-content-text"><p>{body}</p></div></body></html>'


@dataclass
class FakePages:
    pages: list[SourcePage] = field(default_factory=list)
    locked: bool = False
    reads: list[tuple[int, int]] = field(default_factory=list)

    def add(self, page_id: int, title: str, body: str, *, stored_title: str | None = None) -> FakePages:
        url = f"https://en.wikipedia.org/wiki/{title.replace(' ', '_')}"
        self.pages.append(
            SourcePage(page_id, url, stored_title if stored_title is not None else title, html(title, body))
        )
        return self

    async def try_lock_run(self) -> bool:
        return not self.locked

    async def read_batch(self, after_id: int, limit: int) -> list[SourcePage]:
        self.reads.append((after_id, limit))
        return [p for p in sorted(self.pages, key=lambda p: p.id) if p.id > after_id][:limit]


@dataclass
class FakeUow:
    transactions: int = 0
    commit_error: BaseException | None = None

    @asynccontextmanager
    async def transaction(self) -> AsyncIterator[None]:
        self.transactions += 1
        yield
        if self.commit_error is not None:
            raise self.commit_error


@dataclass
class FakeIndex:
    indices: dict[str, dict[int, IndexDocument]] = field(default_factory=dict)
    bodies: dict[str, dict[str, Any]] = field(default_factory=dict)
    aliases: dict[str, list[str]] = field(default_factory=dict)
    fail_ids: set[int] = field(default_factory=set)
    count_offset: int = 0
    bulk_calls: list[int] = field(default_factory=list)
    finished: list[tuple[str, str, str]] = field(default_factory=list)
    fail_delete: bool = False
    concrete: set[str] = field(default_factory=set)  # indices created by hand under the alias name
    refreshed: set[str] = field(default_factory=set)  # like ES with refresh -1: count sees nothing before refresh
    bulk_error: BaseException | None = None  # raised by the next bulk_index (e.g. CancelledError for Ctrl+C)
    switch_error: BaseException | None = None
    schema: dict[str, int | None] = field(default_factory=dict)  # overrides _meta.schema_version per index

    async def alias_targets(self, alias: str) -> list[str]:
        if alias in self.concrete:
            raise AliasTakenError(f"'{alias}' is a concrete index")
        return list(self.aliases.get(alias, []))

    async def list_indices(self, pattern: str) -> list[str]:
        return [name for name in self.indices if fnmatch(name, pattern)]

    async def create_index(self, name: str, options: IndexOptions, *, refresh_interval: str) -> None:
        assert name not in self.indices
        self.indices[name] = {}
        self.bodies[name] = build_index_body(replace(options, refresh_interval=refresh_interval))

    async def schema_version(self, name: str) -> int | None:
        return self.schema.get(name, SCHEMA_VERSION)

    async def bulk_index(self, name: str, documents: Sequence[IndexDocument]) -> BulkResult:
        if self.bulk_error is not None:
            raise self.bulk_error
        self.bulk_calls.append(len(documents))
        failures = tuple(BulkFailure(d.id, "mapper_parsing_exception") for d in documents if d.id in self.fail_ids)
        for doc in documents:
            if doc.id not in self.fail_ids:
                self.indices[name][doc.id] = doc
        return BulkResult(indexed=len(documents) - len(failures), failures=failures)

    async def finish_load(self, name: str, *, refresh_interval: str, wait_for_status: str) -> None:
        self.finished.append((name, refresh_interval, wait_for_status))
        self.refreshed.add(name)

    async def count(self, name: str) -> int:
        return (len(self.indices[name]) if name in self.refreshed else 0) + self.count_offset

    async def switch_alias(self, alias: str, *, to: str, remove_from: Sequence[str]) -> None:
        if self.switch_error is not None:
            raise self.switch_error
        targets = self.aliases.get(alias, [])
        if missing := [old for old in remove_from if old not in targets]:  # ES with must_exist: all or nothing
            raise AliasSwitchRejectedError(f"aliases [{alias}] missing on {missing}")
        self.aliases[alias] = [*(t for t in targets if t not in remove_from), to]

    async def delete_index(self, name: str) -> None:
        if self.fail_delete:
            raise SearchIndexUnavailableError(f"cannot delete index {name}")
        self.indices.pop(name, None)
        for targets in self.aliases.values():
            if name in targets:
                targets.remove(name)


def fake_vector(text: str, dims: int = EMBEDDING_DIMS) -> tuple[float, ...]:
    """Deterministic vector of a text: the same text gives the same vector (idempotent reindex), another text (even a
    permutation of the same bytes) another vector. Values k/128 are exact in float32, so they survive ES unchanged."""
    digest = hashlib.sha256(text.encode()).digest()
    return tuple((digest[i % len(digest)] ^ (i & 0xFF)) / 128 - 1 for i in range(dims))


@dataclass
class FakeEmbedder:
    """``EmbeddingClient`` in memory: records the texts and how many calls were in flight at once."""

    dims: int = EMBEDDING_DIMS
    error: BaseException | None = None  # raised by every call
    fail_texts: set[str] = field(default_factory=set)  # raise ``error`` only for texts containing one of these
    texts: list[str] = field(default_factory=list)
    in_flight: int = 0
    max_in_flight: int = 0
    ready_error: BaseException | None = None

    async def wait_ready(self, timeout_s: float) -> None:
        if self.ready_error is not None:
            raise self.ready_error

    async def embed(self, text: str) -> tuple[float, ...]:
        self.in_flight += 1
        self.max_in_flight = max(self.max_in_flight, self.in_flight)
        try:
            await asyncio.sleep(0)  # let the other calls of the batch start
            self.texts.append(text)
            if self.error is not None and (not self.fail_texts or any(part in text for part in self.fail_texts)):
                raise self.error
            return fake_vector(text, self.dims)
        finally:
            self.in_flight -= 1


@dataclass
class EmbeddingServerBehaviour:
    """What the fake embedding-service does with the next calls."""

    dims: int = EMBEDDING_DIMS
    abort: grpc.StatusCode | None = None
    delay_s: float = 0.0
    texts: list[str] = field(default_factory=list)


@asynccontextmanager
async def fake_embedding_server(behaviour: EmbeddingServerBehaviour) -> AsyncIterator[str]:
    """In-process gRPC server with the contract of ``proto/embedding.proto`` (no model); yields ``host:port``."""

    async def embed(
        request: EmbedRequest, context: grpc.aio.ServicerContext[EmbedRequest, EmbedResponse]
    ) -> EmbedResponse:
        behaviour.texts.append(request.text)
        if behaviour.delay_s:
            await asyncio.sleep(behaviour.delay_s)
        if behaviour.abort is not None:
            await context.abort(behaviour.abort, "fake failure")
        return EmbedResponse(vector=fake_vector(request.text, behaviour.dims))

    server = grpc.aio.server()
    handler = grpc.unary_unary_rpc_method_handler(
        embed, request_deserializer=EmbedRequest.FromString, response_serializer=EmbedResponse.SerializeToString
    )
    server.add_generic_rpc_handlers((grpc.method_handlers_generic_handler(SERVICE_NAME, {"Embed": handler}),))
    port = server.add_insecure_port("127.0.0.1:0")
    await server.start()
    try:
        yield f"127.0.0.1:{port}"
    finally:
        await server.stop(0)

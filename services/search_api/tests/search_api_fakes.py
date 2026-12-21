"""In-memory ``SearchIndex`` and helpers for search-api tests (architecture.md §5: fakes instead of mocks)."""

from __future__ import annotations

from collections.abc import AsyncIterator, Callable, Mapping
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from dataclasses import dataclass, field
from typing import Any

from wse_search_api.business.search.search_service import SearchLimits, WikiSearchService
from wse_search_api.domain.query import Bm25Params
from wse_search_api.domain.result import Readiness, SearchHit, SearchPage


def hit(title: str, score: float) -> SearchHit:
    return SearchHit(title=title, url=f"https://en.wikipedia.org/wiki/{title.replace(' ', '_')}", score=score)


@dataclass
class FakeSearchIndex:
    page: SearchPage = field(default_factory=lambda: SearchPage(hits=(), total=0, took_ms=1))
    error: Exception | None = None
    checks: dict[str, str] = field(default_factory=lambda: {"elasticsearch": "ok", "index": "ok"})
    bodies: list[Mapping[str, Any]] = field(default_factory=list)

    async def search(self, body: Mapping[str, Any]) -> SearchPage:
        self.bodies.append(body)
        if self.error is not None:
            raise self.error
        return self.page

    async def readiness(self) -> Readiness:
        return Readiness(checks=dict(self.checks))


def service(
    index: FakeSearchIndex | None = None,
    *,
    limits: SearchLimits | None = None,
    defaults: Bm25Params | None = None,
    debug: bool = False,
) -> WikiSearchService:
    return WikiSearchService(
        index or FakeSearchIndex(),
        limits=limits or SearchLimits(),
        defaults=defaults or Bm25Params(),
        allow_param_overrides=debug,
    )


def lifespan_of(svc: WikiSearchService) -> Callable[[], AbstractAsyncContextManager[WikiSearchService]]:
    @asynccontextmanager
    async def provide() -> AsyncIterator[WikiSearchService]:
        yield svc

    return provide

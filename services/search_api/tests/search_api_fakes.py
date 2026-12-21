"""In-memory ``SearchIndex`` / ``EmbeddingClient`` and helpers for search-api tests (architecture.md §5: fakes, not mocks)."""

from __future__ import annotations

from collections.abc import AsyncIterator, Callable, Mapping, Sequence
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from dataclasses import dataclass, field
from typing import Any

from embedding_server_fakes import fake_vector
from wse_search_api.api.application import Services
from wse_search_api.business.health.readiness_service import WikiReadinessService
from wse_search_api.business.hybrid.hybrid_service import HybridDefaults, WikiHybridService
from wse_search_api.business.search.search_service import SearchLimits, WikiSearchService
from wse_search_api.business.semantic.semantic_service import RankedLimits, WikiSemanticService
from wse_search_api.business.suggest.suggest_service import SuggestLimits, WikiSuggestService
from wse_search_api.domain.query import Bm25Params, HybridParams, KnnParams
from wse_search_api.domain.result import Readiness, SearchHit, SearchPage
from wse_search_api.domain.suggestion import SuggestedArticle, SuggestPage, SuggestParams, TermCorrection


def hit(title: str, score: float) -> SearchHit:
    return SearchHit(title=title, url=f"https://en.wikipedia.org/wiki/{title.replace(' ', '_')}", score=score)


@dataclass
class FakeSearchIndex:
    """Answers ``page``; a kNN body (``"knn"`` key) gets ``knn_page`` when it is set (hybrid sends both)."""

    page: SearchPage = field(default_factory=lambda: SearchPage(hits=(), total=0, took_ms=1))
    knn_page: SearchPage | None = None
    suggest_page: SuggestPage = field(default_factory=lambda: SuggestPage(articles=(), corrections=(), took_ms=1))
    error: Exception | None = None
    knn_error: Exception | None = None
    checks: dict[str, str] = field(default_factory=lambda: {"elasticsearch": "ok", "index": "ok"})
    bodies: list[Mapping[str, Any]] = field(default_factory=list)

    async def search(self, body: Mapping[str, Any]) -> SearchPage:
        self.bodies.append(body)
        is_knn = "knn" in body
        if is_knn and self.knn_error is not None:
            raise self.knn_error
        if self.error is not None:
            raise self.error
        if is_knn and self.knn_page is not None:
            return self.knn_page
        return self.page

    async def suggest(self, body: Mapping[str, Any]) -> SuggestPage:
        self.bodies.append(body)
        if self.error is not None:
            raise self.error
        return self.suggest_page

    async def readiness(self) -> Readiness:
        return Readiness(checks=dict(self.checks))


def article(title: str) -> SuggestedArticle:
    return SuggestedArticle(title=title, url=f"https://en.wikipedia.org/wiki/{title.replace(' ', '_')}")


def correction(offset: int, length: int, text: str) -> TermCorrection:
    return TermCorrection(offset=offset, length=length, text=text)


def suggest_service(
    index: FakeSearchIndex | None = None, *, limits: SuggestLimits | None = None, params: SuggestParams | None = None
) -> WikiSuggestService:
    return WikiSuggestService(
        index or FakeSearchIndex(), limits=limits or SuggestLimits(), params=params or SuggestParams()
    )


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


@dataclass
class FakeEmbedder:
    """``EmbeddingClient`` in memory: the deterministic vector of the shared fake server, or ``error``."""

    error: Exception | None = None
    ready: str = "ok"
    texts: list[str] = field(default_factory=list)

    async def embed(self, text: str) -> Sequence[float]:
        self.texts.append(text)
        if self.error is not None:
            raise self.error
        return list(fake_vector(text))

    async def readiness(self) -> str:
        return self.ready


def semantic_service(
    index: FakeSearchIndex | None = None,
    embedder: FakeEmbedder | None = None,
    *,
    limits: RankedLimits | None = None,
    defaults: KnnParams | None = None,
    debug: bool = False,
) -> WikiSemanticService:
    return WikiSemanticService(
        index or FakeSearchIndex(),
        embedder or FakeEmbedder(),
        limits=limits or RankedLimits(),
        defaults=defaults or KnnParams(),
        allow_param_overrides=debug,
    )


def hybrid_service(
    index: FakeSearchIndex | None = None,
    embedder: FakeEmbedder | None = None,
    *,
    limits: RankedLimits | None = None,
    hybrid: HybridParams | None = None,
    debug: bool = False,
) -> WikiHybridService:
    return WikiHybridService(
        index or FakeSearchIndex(),
        embedder or FakeEmbedder(),
        limits=limits or RankedLimits(),
        defaults=HybridDefaults(bm25=Bm25Params(), knn=KnnParams(), hybrid=hybrid or HybridParams()),
        allow_param_overrides=debug,
    )


def services(
    index: FakeSearchIndex | None = None, embedder: FakeEmbedder | None = None, *, debug: bool = False
) -> Services:
    index = index or FakeSearchIndex()
    embedder = embedder or FakeEmbedder()
    return Services(
        search=service(index, debug=debug),
        semantic=semantic_service(index, embedder, debug=debug),
        hybrid=hybrid_service(index, embedder, debug=debug),
        suggest=suggest_service(index),
        readiness=WikiReadinessService(index, embedder),
    )


def lifespan_of(svc: Services) -> Callable[[], AbstractAsyncContextManager[Services]]:
    @asynccontextmanager
    async def provide() -> AsyncIterator[Services]:
        yield svc

    return provide

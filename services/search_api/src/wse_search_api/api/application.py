"""Приложение FastAPI: роутеры + обработчики ошибок. ``host`` передаёт сервис через ``service_lifespan``."""

from __future__ import annotations

from collections.abc import AsyncIterator, Callable
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from dataclasses import dataclass

from fastapi import FastAPI

from wse_search_api.api.errors import register_error_handlers
from wse_search_api.api.health.router import router as health_router
from wse_search_api.api.hybrid.router import router as hybrid_router
from wse_search_api.api.search.router import router as search_router
from wse_search_api.api.semantic.router import router as semantic_router
from wse_search_api.api.suggest.router import router as suggest_router
from wse_search_api.business.abstractions import (
    HybridSearchService,
    ReadinessService,
    SearchService,
    SemanticSearchService,
    SuggestService,
)


@dataclass(frozen=True, slots=True)
class Services:
    """То, что ``host`` собирает один раз на процесс и чем пользуются роутеры."""

    search: SearchService
    semantic: SemanticSearchService
    hybrid: HybridSearchService
    suggest: SuggestService
    readiness: ReadinessService


ServiceLifespan = Callable[[], AbstractAsyncContextManager[Services]]


def create_api(service_lifespan: ServiceLifespan, *, version: str) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        async with service_lifespan() as services:
            app.state.services = services
            yield

    app = FastAPI(
        title="wikipedia-search-engine search-api",
        version=version,
        description=(
            "Search over the Wikipedia pages index `wiki_pages`: BM25 `/search` (course HW «BM25 Search API»), kNN "
            "`/semantic` (HW «Vector Search»), BM25 + kNN fused by RRF `/hybrid` and search-box suggestions `/suggest` "
            "(web UI)."
        ),
        lifespan=lifespan,
    )
    register_error_handlers(app)
    app.include_router(search_router)
    app.include_router(semantic_router)
    app.include_router(hybrid_router)
    app.include_router(suggest_router)
    app.include_router(health_router)
    return app

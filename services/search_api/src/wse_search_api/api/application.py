"""The FastAPI application: routers + error handlers. ``host`` supplies the service through ``service_lifespan``."""

from __future__ import annotations

from collections.abc import AsyncIterator, Callable
from contextlib import AbstractAsyncContextManager, asynccontextmanager

from fastapi import FastAPI

from wse_search_api.api.errors import register_error_handlers
from wse_search_api.api.health.router import router as health_router
from wse_search_api.api.search.router import router as search_router
from wse_search_api.business.abstractions import SearchService

ServiceLifespan = Callable[[], AbstractAsyncContextManager[SearchService]]


def create_api(service_lifespan: ServiceLifespan, *, version: str) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        async with service_lifespan() as service:
            app.state.search_service = service
            yield

    app = FastAPI(
        title="wikipedia-search-engine search-api",
        version=version,
        description="BM25 search over the Wikipedia pages index `wiki_pages` (course HW «BM25 Search API»).",
        lifespan=lifespan,
    )
    register_error_handlers(app)
    app.include_router(search_router)
    app.include_router(health_router)
    return app

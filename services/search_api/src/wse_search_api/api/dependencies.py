"""Per-request access to the services built once by ``host`` (stored on ``app.state`` by the lifespan)."""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends, Request

from wse_search_api.business.abstractions import SearchService


def search_service(request: Request) -> SearchService:
    service: SearchService = request.app.state.search_service
    return service


SearchServiceDep = Annotated[SearchService, Depends(search_service)]

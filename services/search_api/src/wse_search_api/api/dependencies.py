"""Доступ из запроса к сервисам, которые ``host`` собирает один раз (lifespan кладёт их в ``app.state``)."""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends, Request

from wse_search_api.business.abstractions import (
    HybridSearchService,
    ReadinessService,
    SearchService,
    SemanticSearchService,
    SuggestService,
)


def search_service(request: Request) -> SearchService:
    service: SearchService = request.app.state.services.search
    return service


def semantic_service(request: Request) -> SemanticSearchService:
    service: SemanticSearchService = request.app.state.services.semantic
    return service


def hybrid_service(request: Request) -> HybridSearchService:
    service: HybridSearchService = request.app.state.services.hybrid
    return service


def suggest_service(request: Request) -> SuggestService:
    service: SuggestService = request.app.state.services.suggest
    return service


def readiness_service(request: Request) -> ReadinessService:
    service: ReadinessService = request.app.state.services.readiness
    return service


SearchServiceDep = Annotated[SearchService, Depends(search_service)]
SemanticServiceDep = Annotated[SemanticSearchService, Depends(semantic_service)]
HybridServiceDep = Annotated[HybridSearchService, Depends(hybrid_service)]
SuggestServiceDep = Annotated[SuggestService, Depends(suggest_service)]
ReadinessServiceDep = Annotated[ReadinessService, Depends(readiness_service)]

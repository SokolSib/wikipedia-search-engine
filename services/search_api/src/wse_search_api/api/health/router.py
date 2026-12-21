"""``GET /health`` (liveness: процесс отвечает) и ``GET /ready`` (Elasticsearch, индекс и embedding-service
пригодны к работе)."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter
from fastapi.responses import JSONResponse

from wse_search_api.api.dependencies import ReadinessServiceDep

router = APIRouter(tags=["health"])


@router.get("/health", summary="Liveness")
@router.head("/health", include_in_schema=False)  # пробы балансировщика нагрузки
async def health() -> dict[str, str]:
    return {"status": "ok"}


@router.get(
    "/ready",
    summary="Readiness: Elasticsearch answers, the alias exists with the contract schema, embedding-service is ready",
    responses={503: {"description": "Not ready: the checks say why"}},
)
@router.head("/ready", include_in_schema=False)
async def ready(service: ReadinessServiceDep) -> JSONResponse:
    readiness = await service.readiness()
    body: dict[str, Any] = {"status": "ready" if readiness.ready else "not_ready", "checks": readiness.checks}
    return JSONResponse(body, status_code=200 if readiness.ready else 503)

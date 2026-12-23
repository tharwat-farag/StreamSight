"""Health and platform component status routes."""

from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Request

from services.api import API_VERSION
from services.api.schemas import HealthResponse, PipelineHealthResponse
from services.api.services.health_service import check_pipeline_health

router = APIRouter(tags=["health"])


@router.get("/health", response_model=HealthResponse)
def get_health(request: Request) -> HealthResponse:
    db = request.app.state.db
    settings = request.app.state.settings
    ch_ok, _ = db.ping()
    return HealthResponse(
        status="ok" if ch_ok else "degraded",
        api_status="ok",
        clickhouse_status="healthy" if ch_ok else "unavailable",
        version=API_VERSION,
        environment=settings.api_env,
        checked_at=datetime.now(timezone.utc),
    )


@router.get("/api/v1/pipeline/health", response_model=PipelineHealthResponse)
def get_pipeline_health(request: Request) -> PipelineHealthResponse:
    return PipelineHealthResponse.model_validate(
        check_pipeline_health(request.app.state.settings, request.app.state.db)
    )

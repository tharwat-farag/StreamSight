"""Metrics explorer API routes."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Query, Request

from services.api.schemas import MetricsResponse

router = APIRouter(prefix="/api/v1/metrics", tags=["metrics"])


@router.get("", response_model=MetricsResponse)
def list_metrics(
    request: Request,
    metric_name: str | None = Query(default=None, max_length=128),
    service: str | None = Query(default=None, max_length=128),
    start_time: datetime | None = Query(default=None),
    end_time: datetime | None = Query(default=None),
    interval: Literal["1m", "5m", "15m", "1h", "1d"] = Query(default="5m"),
    page: int = Query(default=1, ge=1, le=10000),
    page_size: int = Query(default=50, ge=1, le=200),
) -> MetricsResponse:
    repo = request.app.state.repo
    data = repo.list_metrics(
        metric_name=metric_name,
        service_name=service,
        start_time=start_time,
        end_time=end_time,
        interval=interval,
        page=page,
        page_size=page_size,
    )
    return MetricsResponse.model_validate(data)

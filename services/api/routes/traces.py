"""Distributed traces query API routes."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Query, Request

from services.api.schemas import TracesResponse

router = APIRouter(prefix="/api/v1/traces", tags=["traces"])


@router.get("", response_model=TracesResponse)
def list_traces(
    request: Request,
    trace_id: str | None = Query(default=None, max_length=128),
    service: str | None = Query(default=None, max_length=128),
    status: Literal["OK", "ERROR"] | None = Query(default=None),
    min_duration_ms: float | None = Query(default=None, ge=0.0, le=3_600_000.0),
    max_duration_ms: float | None = Query(default=None, ge=0.0, le=3_600_000.0),
    start_time: datetime | None = Query(default=None),
    end_time: datetime | None = Query(default=None),
    sort_by: Literal["timestamp", "duration_ms", "service_name", "status"] = Query(default="timestamp"),
    sort_dir: Literal["asc", "desc"] = Query(default="desc"),
    page: int = Query(default=1, ge=1, le=10000),
    page_size: int = Query(default=50, ge=1, le=200),
) -> TracesResponse:
    repo = request.app.state.repo
    data = repo.list_traces(
        trace_id=trace_id,
        service_name=service,
        status=status,
        min_duration_ms=min_duration_ms,
        max_duration_ms=max_duration_ms,
        start_time=start_time,
        end_time=end_time,
        sort_by=sort_by,
        sort_dir=sort_dir,
        page=page,
        page_size=page_size,
    )
    return TracesResponse.model_validate(data)

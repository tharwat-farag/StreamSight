"""Logs query API routes."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Query, Request

from services.api.schemas import LogsResponse

router = APIRouter(prefix="/api/v1/logs", tags=["logs"])


@router.get("", response_model=LogsResponse)
def list_logs(
    request: Request,
    service: str | None = Query(default=None, max_length=128),
    level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] | None = Query(default=None),
    search: str | None = Query(default=None, max_length=200),
    start_time: datetime | None = Query(default=None),
    end_time: datetime | None = Query(default=None),
    sort_by: Literal["timestamp", "service_name", "level"] = Query(default="timestamp"),
    sort_dir: Literal["asc", "desc"] = Query(default="desc"),
    page: int = Query(default=1, ge=1, le=10000),
    page_size: int = Query(default=50, ge=1, le=200),
) -> LogsResponse:
    repo = request.app.state.repo
    data = repo.list_logs(
        service_name=service,
        level=level,
        search=search,
        start_time=start_time,
        end_time=end_time,
        sort_by=sort_by,
        sort_dir=sort_dir,
        page=page,
        page_size=page_size,
    )
    return LogsResponse.model_validate(data)

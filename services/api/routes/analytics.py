"""Analytics aggregation routes."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Query, Request

from services.api.schemas import (
    ErrorsAnalyticsResponse,
    LatencyAnalyticsResponse,
    OverviewResponse,
    ServicesAnalyticsResponse,
    TimeseriesResponse,
)

router = APIRouter(prefix="/api/v1/analytics", tags=["analytics"])


@router.get("/overview", response_model=OverviewResponse)
def get_overview(
    request: Request,
    service: str | None = Query(default=None, max_length=128),
    start_time: datetime | None = Query(default=None),
    end_time: datetime | None = Query(default=None),
) -> OverviewResponse:
    return OverviewResponse.model_validate(
        request.app.state.repo.get_overview(
            start_time=start_time, end_time=end_time, service_name=service
        )
    )


@router.get("/services", response_model=ServicesAnalyticsResponse)
def get_services(
    request: Request,
    start_time: datetime | None = Query(default=None),
    end_time: datetime | None = Query(default=None),
) -> ServicesAnalyticsResponse:
    return ServicesAnalyticsResponse.model_validate(
        request.app.state.repo.get_services_analytics(start_time=start_time, end_time=end_time)
    )


@router.get("/errors", response_model=ErrorsAnalyticsResponse)
def get_errors(
    request: Request,
    service: str | None = Query(default=None, max_length=128),
    start_time: datetime | None = Query(default=None),
    end_time: datetime | None = Query(default=None),
    interval: Literal["1m", "5m", "15m", "1h", "1d"] = Query(default="5m"),
) -> ErrorsAnalyticsResponse:
    return ErrorsAnalyticsResponse.model_validate(
        request.app.state.repo.get_errors_analytics(
            service_name=service, start_time=start_time, end_time=end_time, interval=interval
        )
    )


@router.get("/latency", response_model=LatencyAnalyticsResponse)
def get_latency(
    request: Request,
    service: str | None = Query(default=None, max_length=128),
    start_time: datetime | None = Query(default=None),
    end_time: datetime | None = Query(default=None),
) -> LatencyAnalyticsResponse:
    return LatencyAnalyticsResponse.model_validate(
        request.app.state.repo.get_latency_analytics(
            service_name=service, start_time=start_time, end_time=end_time
        )
    )


@router.get("/timeseries", response_model=TimeseriesResponse)
def get_timeseries(
    request: Request,
    service: str | None = Query(default=None, max_length=128),
    start_time: datetime | None = Query(default=None),
    end_time: datetime | None = Query(default=None),
    interval: Literal["1m", "5m", "15m", "1h", "1d"] = Query(default="5m"),
) -> TimeseriesResponse:
    return TimeseriesResponse.model_validate(
        request.app.state.repo.get_timeseries(
            service_name=service, start_time=start_time, end_time=end_time, interval=interval
        )
    )

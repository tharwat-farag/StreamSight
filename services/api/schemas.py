"""Pydantic v2 schemas for StreamSight Data Serving API responses."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field


class HealthResponse(BaseModel):
    status: Literal["ok", "degraded"]
    api_status: Literal["ok"]
    clickhouse_status: Literal["healthy", "unavailable"]
    version: str
    environment: str
    checked_at: datetime


class TimeRangeInfo(BaseModel):
    earliest: datetime | None = None
    latest: datetime | None = None


class OverviewResponse(BaseModel):
    total_events: int
    total_logs: int
    total_metrics: int
    total_traces: int
    error_count: int
    error_rate: float = Field(description="Fraction of error/critical logs and error spans in range (0-1).")
    active_services: int
    events_per_second: float
    time_range: TimeRangeInfo
    unique_logs: int
    unique_metrics: int
    unique_traces: int


class LogItem(BaseModel):
    event_id: str
    timestamp: datetime
    service_name: str
    service_id: str
    environment: str
    region: str
    service_version: str
    level: str
    message: str
    trace_id: str | None = None
    span_id: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)
    source_topic: str


class LogsResponse(BaseModel):
    items: list[LogItem]
    total: int
    page: int
    page_size: int
    total_pages: int


class MetricPoint(BaseModel):
    bucket: datetime
    service_name: str
    metric_name: str
    metric_type: str
    unit: str
    avg_value: float
    min_value: float
    max_value: float
    sample_count: int


class MetricEventItem(BaseModel):
    event_id: str
    timestamp: datetime
    service_name: str
    environment: str
    region: str
    metric_name: str
    metric_type: str
    metric_value: float
    unit: str
    labels: dict[str, Any] = Field(default_factory=dict)


class MetricsResponse(BaseModel):
    series: list[MetricPoint]
    events: list[MetricEventItem]
    available_metrics: list[str]
    total_events: int
    page: int
    page_size: int
    interval: str


class TraceSpanItem(BaseModel):
    event_id: str
    timestamp: datetime
    trace_id: str
    span_id: str
    parent_span_id: str | None = None
    service_name: str
    environment: str
    region: str
    operation_name: str
    duration_ms: float
    status: str
    attributes: dict[str, Any] = Field(default_factory=dict)


class TracesResponse(BaseModel):
    items: list[TraceSpanItem]
    total: int
    page: int
    page_size: int
    total_pages: int
    waterfall_supported: bool = True


class ServiceSummaryItem(BaseModel):
    service_name: str
    environment: str
    region: str
    total_events: int
    log_count: int
    metric_count: int
    trace_count: int
    error_count: int
    error_rate: float
    avg_latency_ms: float | None = None
    p95_latency_ms: float | None = None
    latest_event_at: datetime | None = None
    status_note: str = "observed_activity_only"


class ServicesAnalyticsResponse(BaseModel):
    items: list[ServiceSummaryItem]
    total_services: int


class ErrorBreakdownItem(BaseModel):
    service_name: str
    level: str
    error_count: int


class ErrorTrendPoint(BaseModel):
    bucket: datetime
    error_count: int
    total_logs: int
    error_rate: float


class ErrorsAnalyticsResponse(BaseModel):
    total_errors: int
    by_service_and_level: list[ErrorBreakdownItem]
    trend: list[ErrorTrendPoint]
    interval: str


class LatencyServiceItem(BaseModel):
    service_name: str
    span_count: int
    avg_duration_ms: float
    p50_duration_ms: float
    p95_duration_ms: float
    max_duration_ms: float
    error_span_count: int


class LatencyAnalyticsResponse(BaseModel):
    items: list[LatencyServiceItem]


class TimeseriesPoint(BaseModel):
    bucket: datetime
    logs: int
    metrics: int
    traces: int
    total: int
    errors: int


class TimeseriesResponse(BaseModel):
    points: list[TimeseriesPoint]
    interval: str


class ComponentHealthItem(BaseModel):
    component: str
    status: Literal["healthy", "degraded", "unavailable", "unknown"]
    detail: str
    latency_ms: float | None = None
    checked_at: datetime


class PipelineHealthResponse(BaseModel):
    overall_status: Literal["healthy", "degraded", "unknown"]
    components: list[ComponentHealthItem]
    checked_at: datetime


class TableQualitySummary(BaseModel):
    table: str
    total_rows: int
    unique_events: int | None = None
    duplicate_rows: int | None = None
    earliest: datetime | None = None
    latest: datetime | None = None


class QualitySummaryResponse(BaseModel):
    source: str = "clickhouse_readonly"
    tables: list[TableQualitySummary]
    total_duplicate_rows: int
    note: str
    checked_at: datetime

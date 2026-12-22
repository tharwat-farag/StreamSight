"""Reusable Data Quality validation framework for all six StreamSight event contracts."""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from streaming.schemas import LogEvent, MetricEvent, TraceEvent


@dataclass(frozen=True)
class QualityResult:
    """Structured outcome of validating a single record against data quality rules."""

    passed: bool
    stream_name: str
    rule_name: str
    field: str | None = None
    reason: str | None = None
    event_id: str | None = None


def _ok(stream_name: str, event_id: str | None = None) -> QualityResult:
    return QualityResult(passed=True, stream_name=stream_name, rule_name="all_passed", event_id=event_id)


def _fail(
    stream_name: str,
    rule_name: str,
    field: str,
    reason: str,
    event_id: str | None = None,
) -> QualityResult:
    return QualityResult(
        passed=False,
        stream_name=stream_name,
        rule_name=rule_name,
        field=field,
        reason=reason,
        event_id=event_id,
    )


def _parse_utc(raw: Any, field: str) -> datetime:
    if isinstance(raw, datetime):
        dt = raw
    elif isinstance(raw, str) and raw.strip():
        normalized = raw[:-1] + "+00:00" if raw.endswith("Z") else raw
        dt = datetime.fromisoformat(normalized)
    else:
        raise ValueError(f"{field} must be a valid UTC ISO-8601 timestamp")
    if dt.tzinfo is None or dt.utcoffset() != timedelta(0):
        raise ValueError(f"{field} must be timezone-aware UTC (+00:00)")
    return dt


def validate_quality(stream_name: str, payload: dict[str, Any]) -> QualityResult:
    """Validate a decoded JSON dict against the exact Day 2/Day 3 contract for ``stream_name``."""
    event_id = payload.get("event_id") if isinstance(payload.get("event_id"), str) else None

    if stream_name == "logs":
        try:
            LogEvent.from_dict(payload)
        except (KeyError, TypeError, ValueError) as exc:
            return _fail(stream_name, "log_schema_contract", "record", str(exc), event_id)
        return _ok(stream_name, event_id)

    if stream_name == "metrics":
        try:
            MetricEvent.from_dict(payload)
        except (KeyError, TypeError, ValueError) as exc:
            return _fail(stream_name, "metric_schema_contract", "record", str(exc), event_id)
        return _ok(stream_name, event_id)

    if stream_name == "traces":
        try:
            TraceEvent.from_dict(payload)
        except (KeyError, TypeError, ValueError) as exc:
            return _fail(stream_name, "trace_schema_contract", "record", str(exc), event_id)
        return _ok(stream_name, event_id)

    if stream_name in ("log_aggregates", "metric_aggregates", "trace_aggregates"):
        return _validate_aggregate(stream_name, payload)

    return _fail(stream_name, "supported_stream", "stream_name", f"Unsupported stream: {stream_name}")


def _validate_aggregate(stream_name: str, payload: dict[str, Any]) -> QualityResult:
    try:
        ws = _parse_utc(payload.get("window_start"), "window_start")
    except ValueError as exc:
        return _fail(stream_name, "utc_timestamp", "window_start", str(exc))
    try:
        we = _parse_utc(payload.get("window_end"), "window_end")
    except ValueError as exc:
        return _fail(stream_name, "utc_timestamp", "window_end", str(exc))
    if ws >= we:
        return _fail(stream_name, "window_ordering", "window_start", "window_start must be earlier than window_end")

    svc = payload.get("service_name")
    if not isinstance(svc, str) or not svc.strip():
        return _fail(stream_name, "required_string", "service_name", "service_name must be non-empty")

    if stream_name == "log_aggregates":
        for field in ("total_count", "error_count"):
            val = payload.get(field)
            if isinstance(val, bool) or not isinstance(val, int) or val < 0:
                return _fail(stream_name, "non_negative_int", field, f"{field} must be a non-negative integer")
        if payload["error_count"] > payload["total_count"]:
            return _fail(stream_name, "error_lte_total", "error_count", "error_count cannot exceed total_count")
        if not isinstance(payload.get("counts_by_level"), dict):
            return _fail(stream_name, "valid_dict", "counts_by_level", "counts_by_level must be a dict")
        return _ok(stream_name)

    if stream_name == "metric_aggregates":
        obs = payload.get("observation_count")
        if isinstance(obs, bool) or not isinstance(obs, int) or obs < 0:
            return _fail(stream_name, "non_negative_int", "observation_count", "observation_count must be >= 0")
        min_v = payload.get("min_value")
        max_v = payload.get("max_value")
        for field, val in (("min_value", min_v), ("max_value", max_v)):
            if isinstance(val, bool) or not isinstance(val, (int, float)) or not math.isfinite(val):
                return _fail(stream_name, "finite_number", field, f"{field} must be a finite number")
        if min_v > max_v:
            return _fail(stream_name, "min_lte_max", "min_value", "min_value cannot exceed max_value")
        metric_type = payload.get("metric_type")
        if metric_type not in ("Counter", "Gauge", "Histogram"):
            return _fail(stream_name, "valid_metric_type", "metric_type", f"Invalid metric_type: {metric_type!r}")
        if metric_type == "Counter" and payload.get("avg_value") is not None:
            return _fail(stream_name, "counter_avg_nullable", "avg_value", "Counter avg_value must remain null")
        return _ok(stream_name)

    # trace_aggregates
    for field in ("unique_trace_count", "span_count", "root_span_count", "error_span_count"):
        val = payload.get(field)
        if isinstance(val, bool) or not isinstance(val, int) or val < 0:
            return _fail(stream_name, "non_negative_int", field, f"{field} must be a non-negative integer")
    if payload["error_span_count"] > payload["span_count"]:
        return _fail(stream_name, "error_lte_spans", "error_span_count", "error_span_count cannot exceed span_count")
    if payload["root_span_count"] > payload["span_count"]:
        return _fail(stream_name, "root_lte_spans", "root_span_count", "root_span_count cannot exceed span_count")
    for field in ("avg_span_duration_ms", "max_span_duration_ms"):
        val = payload.get(field)
        if isinstance(val, bool) or not isinstance(val, (int, float)) or not math.isfinite(val) or val < 0:
            return _fail(stream_name, "non_negative_float", field, f"{field} must be finite and >= 0")
    return _ok(stream_name)

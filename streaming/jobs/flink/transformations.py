"""Reusable event transformations for the StreamSight Flink pipeline."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any


def _utc_iso(ts: datetime | None = None) -> str:
    value = ts if ts is not None else datetime.now(timezone.utc)
    return value.astimezone(timezone.utc).isoformat()


def _normalize_timestamp_str(raw_ts: str) -> str:
    normalized = raw_ts[:-1] + "+00:00" if raw_ts.endswith("Z") else raw_ts
    return datetime.fromisoformat(normalized).astimezone(timezone.utc).isoformat()


def transform_log(
    event: dict[str, Any],
    source_topic: str,
    processed_at: datetime | None = None,
) -> dict[str, Any]:
    """Normalize log fields and attach processing metadata without altering event time."""
    return {
        "event_id": event["event_id"],
        "timestamp": _normalize_timestamp_str(event["timestamp"]),
        "service_name": event["service_name"].strip().lower(),
        "level": event["level"].strip().upper(),
        "message": event["message"].strip(),
        "environment": event["environment"].strip().lower(),
        "trace_id": event.get("trace_id"),
        "span_id": event.get("span_id"),
        "metadata": dict(event.get("metadata", {})),
        "processed_at": _utc_iso(processed_at),
        "processing_stage": "transformed",
        "source_topic": source_topic,
    }


def transform_metric(
    event: dict[str, Any],
    source_topic: str,
    processed_at: datetime | None = None,
) -> dict[str, Any]:
    """Normalize metric fields while preserving exact numeric value and metric type."""
    return {
        "event_id": event["event_id"],
        "timestamp": _normalize_timestamp_str(event["timestamp"]),
        "service_name": event["service_name"].strip().lower(),
        "metric_name": event["metric_name"].strip().lower(),
        "metric_type": event["metric_type"],
        "metric_value": event["metric_value"],
        "unit": event["unit"].strip().lower(),
        "environment": event["environment"].strip().lower(),
        "labels": dict(event.get("labels", {})),
        "processed_at": _utc_iso(processed_at),
        "processing_stage": "transformed",
        "source_topic": source_topic,
    }


def transform_trace(
    event: dict[str, Any],
    source_topic: str,
    processed_at: datetime | None = None,
) -> dict[str, Any]:
    """Normalize trace span fields while preserving trace hierarchy and duration."""
    return {
        "event_id": event["event_id"],
        "timestamp": _normalize_timestamp_str(event["timestamp"]),
        "service_name": event["service_name"].strip().lower(),
        "trace_id": event["trace_id"].strip().lower(),
        "span_id": event["span_id"].strip().lower(),
        "parent_span_id": (
            event["parent_span_id"].strip().lower()
            if event.get("parent_span_id") is not None
            else None
        ),
        "operation_name": event["operation_name"].strip(),
        "duration_ms": round(float(event["duration_ms"]), 2),
        "status": event["status"].strip().upper(),
        "attributes": dict(event.get("attributes", {})),
        "processed_at": _utc_iso(processed_at),
        "processing_stage": "transformed",
        "source_topic": source_topic,
    }

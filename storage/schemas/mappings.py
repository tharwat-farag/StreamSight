"""Explicit schema mappings from Day 3 Kafka JSON payloads to storage rows.

Preserves exact event IDs, UTC timestamps, service metadata, trace hierarchy,
metric semantics, and aggregation semantics without inventing unavailable fields.
"""

from __future__ import annotations

import json
import math
from datetime import datetime, timedelta, timezone
from typing import Any, Callable


class MappingError(ValueError):
    """Raised when an incoming Kafka record cannot be mapped to a storage row."""


def parse_utc_datetime(raw: Any, field_name: str) -> datetime:
    """Parse an ISO-8601 UTC timestamp into a timezone-aware UTC datetime."""
    if isinstance(raw, datetime):
        dt = raw
    elif isinstance(raw, str) and raw.strip():
        normalized = raw[:-1] + "+00:00" if raw.endswith("Z") else raw
        try:
            dt = datetime.fromisoformat(normalized)
        except ValueError as exc:
            raise MappingError(
                f"Invalid timestamp for {field_name}: {raw!r}"
            ) from exc
    else:
        raise MappingError(f"Missing or invalid timestamp for {field_name}: {raw!r}")

    if dt.tzinfo is None or dt.utcoffset() is None:
        raise MappingError(f"Timestamp {field_name} must be timezone-aware UTC")
    if dt.utcoffset() != timedelta(0):
        raise MappingError(f"Timestamp {field_name} must have UTC offset +00:00")
    return dt.astimezone(timezone.utc)


def _require_str(payload: dict[str, Any], field_name: str) -> str:
    value = payload.get(field_name)
    if not isinstance(value, str) or not value.strip():
        raise MappingError(f"Missing or invalid string field: {field_name}")
    return value


def _optional_str(payload: dict[str, Any], field_name: str) -> str | None:
    value = payload.get(field_name)
    if value is None:
        return None
    if not isinstance(value, str):
        raise MappingError(f"Field {field_name} must be a string or null")
    return value


def _require_int(payload: dict[str, Any], field_name: str) -> int:
    value = payload.get(field_name)
    if isinstance(value, bool) or not isinstance(value, int):
        raise MappingError(f"Missing or invalid integer field: {field_name}")
    return value


def _require_float(payload: dict[str, Any], field_name: str) -> float:
    value = payload.get(field_name)
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise MappingError(f"Missing or invalid numeric field: {field_name}")
    result = float(value)
    if not math.isfinite(result):
        raise MappingError(f"Numeric field {field_name} must be finite")
    return result


def _optional_float(payload: dict[str, Any], field_name: str) -> float | None:
    value = payload.get(field_name)
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise MappingError(f"Field {field_name} must be numeric or null")
    result = float(value)
    if not math.isfinite(result):
        raise MappingError(f"Numeric field {field_name} must be finite")
    return result


def _json_dumps_dict(value: Any, field_name: str) -> str:
    if value is None:
        return "{}"
    if not isinstance(value, dict):
        raise MappingError(f"Field {field_name} must be a JSON object")
    try:
        return json.dumps(value, sort_keys=True, allow_nan=False)
    except (TypeError, ValueError) as exc:
        raise MappingError(f"Field {field_name} is not JSON-serializable") from exc


def _extract_service_metadata(payload: dict[str, Any]) -> tuple[str, str, str, str]:
    raw_meta = payload.get("service_metadata")
    if isinstance(raw_meta, dict):
        return (
            str(raw_meta.get("service_id", "unknown")),
            str(raw_meta.get("region", "unknown")),
            str(raw_meta.get("service_version", "unknown")),
            str(payload.get("enrichment_status", "unknown")),
        )
    return ("unknown", "unknown", "unknown", str(payload.get("enrichment_status", "unknown")))


def map_log_record(payload: dict[str, Any]) -> dict[str, Any]:
    """Map a ``processed.logs`` JSON object to a normalized storage row."""
    service_id, region, service_version, enrichment_status = _extract_service_metadata(payload)
    return {
        "event_id": _require_str(payload, "event_id"),
        "timestamp": parse_utc_datetime(payload.get("timestamp"), "timestamp"),
        "service_name": _require_str(payload, "service_name"),
        "service_id": service_id,
        "environment": _require_str(payload, "environment"),
        "region": region,
        "service_version": service_version,
        "enrichment_status": enrichment_status,
        "level": _require_str(payload, "level"),
        "message": _require_str(payload, "message"),
        "trace_id": _optional_str(payload, "trace_id"),
        "span_id": _optional_str(payload, "span_id"),
        "metadata_json": _json_dumps_dict(payload.get("metadata"), "metadata"),
        "processed_at": parse_utc_datetime(payload.get("processed_at"), "processed_at"),
        "processing_stage": _require_str(payload, "processing_stage"),
        "source_topic": _require_str(payload, "source_topic"),
    }


def map_metric_record(payload: dict[str, Any]) -> dict[str, Any]:
    """Map a ``processed.metrics`` JSON object to a normalized storage row."""
    service_id, region, service_version, enrichment_status = _extract_service_metadata(payload)
    return {
        "event_id": _require_str(payload, "event_id"),
        "timestamp": parse_utc_datetime(payload.get("timestamp"), "timestamp"),
        "service_name": _require_str(payload, "service_name"),
        "service_id": service_id,
        "environment": _require_str(payload, "environment"),
        "region": region,
        "service_version": service_version,
        "enrichment_status": enrichment_status,
        "metric_name": _require_str(payload, "metric_name"),
        "metric_type": _require_str(payload, "metric_type"),
        "metric_value": _require_float(payload, "metric_value"),
        "unit": _require_str(payload, "unit"),
        "labels_json": _json_dumps_dict(payload.get("labels"), "labels"),
        "processed_at": parse_utc_datetime(payload.get("processed_at"), "processed_at"),
        "processing_stage": _require_str(payload, "processing_stage"),
        "source_topic": _require_str(payload, "source_topic"),
    }


def map_trace_record(payload: dict[str, Any]) -> dict[str, Any]:
    """Map a ``processed.traces`` JSON object to a normalized storage row."""
    service_id, region, service_version, enrichment_status = _extract_service_metadata(payload)
    environment = payload.get("environment")
    if not isinstance(environment, str) or not environment.strip():
        raw_meta = payload.get("service_metadata")
        if isinstance(raw_meta, dict) and isinstance(raw_meta.get("environment"), str):
            environment = raw_meta["environment"]
        else:
            environment = "unknown"

    return {
        "event_id": _require_str(payload, "event_id"),
        "timestamp": parse_utc_datetime(payload.get("timestamp"), "timestamp"),
        "trace_id": _require_str(payload, "trace_id"),
        "span_id": _require_str(payload, "span_id"),
        "parent_span_id": _optional_str(payload, "parent_span_id"),
        "service_name": _require_str(payload, "service_name"),
        "service_id": service_id,
        "environment": environment,
        "region": region,
        "service_version": service_version,
        "enrichment_status": enrichment_status,
        "operation_name": _require_str(payload, "operation_name"),
        "duration_ms": _require_float(payload, "duration_ms"),
        "status": _require_str(payload, "status"),
        "attributes_json": _json_dumps_dict(payload.get("attributes"), "attributes"),
        "processed_at": parse_utc_datetime(payload.get("processed_at"), "processed_at"),
        "processing_stage": _require_str(payload, "processing_stage"),
        "source_topic": _require_str(payload, "source_topic"),
    }


def map_log_aggregate_record(payload: dict[str, Any]) -> dict[str, Any]:
    """Map an ``analytics.log_aggregates`` JSON object to a normalized storage row."""
    return {
        "window_start": parse_utc_datetime(payload.get("window_start"), "window_start"),
        "window_end": parse_utc_datetime(payload.get("window_end"), "window_end"),
        "service_name": _require_str(payload, "service_name"),
        "total_count": _require_int(payload, "total_count"),
        "error_count": _require_int(payload, "error_count"),
        "counts_by_level_json": _json_dumps_dict(
            payload.get("counts_by_level"), "counts_by_level"
        ),
    }


def map_metric_aggregate_record(payload: dict[str, Any]) -> dict[str, Any]:
    """Map an ``analytics.metric_aggregates`` JSON object to a normalized storage row."""
    return {
        "window_start": parse_utc_datetime(payload.get("window_start"), "window_start"),
        "window_end": parse_utc_datetime(payload.get("window_end"), "window_end"),
        "service_name": _require_str(payload, "service_name"),
        "metric_name": _require_str(payload, "metric_name"),
        "metric_type": _require_str(payload, "metric_type"),
        "unit": _require_str(payload, "unit"),
        "observation_count": _require_int(payload, "observation_count"),
        "min_value": _require_float(payload, "min_value"),
        "max_value": _require_float(payload, "max_value"),
        "avg_value": _optional_float(payload, "avg_value"),
        "counter_delta": _optional_float(payload, "counter_delta"),
    }


def map_trace_aggregate_record(payload: dict[str, Any]) -> dict[str, Any]:
    """Map an ``analytics.trace_aggregates`` JSON object to a normalized storage row."""
    return {
        "window_start": parse_utc_datetime(payload.get("window_start"), "window_start"),
        "window_end": parse_utc_datetime(payload.get("window_end"), "window_end"),
        "service_name": _require_str(payload, "service_name"),
        "unique_trace_count": _require_int(payload, "unique_trace_count"),
        "span_count": _require_int(payload, "span_count"),
        "root_span_count": _require_int(payload, "root_span_count"),
        "error_span_count": _require_int(payload, "error_span_count"),
        "avg_span_duration_ms": _require_float(payload, "avg_span_duration_ms"),
        "max_span_duration_ms": _require_float(payload, "max_span_duration_ms"),
        "aggregation_scope": _require_str(payload, "aggregation_scope"),
    }


STREAM_MAPPERS: dict[str, Callable[[dict[str, Any]], dict[str, Any]]] = {
    "logs": map_log_record,
    "metrics": map_metric_record,
    "traces": map_trace_record,
    "log_aggregates": map_log_aggregate_record,
    "metric_aggregates": map_metric_aggregate_record,
    "trace_aggregates": map_trace_aggregate_record,
}


def map_stream_payload(stream_name: str, raw_json: str | bytes) -> dict[str, Any]:
    """Decode UTF-8 JSON and map it to the normalized row for ``stream_name``."""
    mapper = STREAM_MAPPERS.get(stream_name)
    if mapper is None:
        raise MappingError(f"Unsupported stream name: {stream_name!r}")

    try:
        text = raw_json.decode("utf-8") if isinstance(raw_json, (bytes, bytearray)) else raw_json
        payload = json.loads(text)
    except (UnicodeDecodeError, json.JSONDecodeError, TypeError) as exc:
        raise MappingError(f"Malformed JSON for stream {stream_name}: {exc}") from exc

    if not isinstance(payload, dict):
        raise MappingError(
            f"Expected JSON object for stream {stream_name}, got {type(payload).__name__}"
        )
    return mapper(payload)

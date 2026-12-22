"""Validation and DLQ payload construction for incoming telemetry events."""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Callable

from streaming.schemas import LogEvent, MetricEvent, TraceEvent

_SchemaParser = Callable[[dict[str, Any]], LogEvent | MetricEvent | TraceEvent]


@dataclass(frozen=True)
class ValidationResult:
    """Outcome of parsing and validating a raw Kafka JSON payload."""

    is_valid: bool
    event_type: str
    source_topic: str
    parsed: dict[str, Any] | None = None
    error_reason: str | None = None
    raw_payload: str = ""
    event_id: str | None = None


def _validate_with_schema(
    raw_payload: str,
    *,
    event_type: str,
    source_topic: str,
    parser: _SchemaParser,
    required_keys: tuple[str, ...],
) -> ValidationResult:
    if not isinstance(raw_payload, str) or not raw_payload.strip():
        return ValidationResult(
            is_valid=False,
            event_type=event_type,
            source_topic=source_topic,
            error_reason="Empty or non-string payload",
            raw_payload="" if raw_payload is None else str(raw_payload),
        )

    try:
        decoded = json.loads(raw_payload)
    except json.JSONDecodeError as exc:
        return ValidationResult(
            is_valid=False,
            event_type=event_type,
            source_topic=source_topic,
            error_reason=f"Malformed JSON: {exc.msg}",
            raw_payload=raw_payload,
        )

    if not isinstance(decoded, dict):
        return ValidationResult(
            is_valid=False,
            event_type=event_type,
            source_topic=source_topic,
            error_reason=f"Expected JSON object, got {type(decoded).__name__}",
            raw_payload=raw_payload,
        )

    event_id = decoded.get("event_id") if isinstance(decoded.get("event_id"), str) else None
    missing = [key for key in required_keys if key not in decoded]
    if missing:
        return ValidationResult(
            is_valid=False,
            event_type=event_type,
            source_topic=source_topic,
            error_reason=f"Missing required field(s): {', '.join(missing)}",
            raw_payload=raw_payload,
            event_id=event_id,
        )

    try:
        event = parser(decoded)
    except (KeyError, TypeError, ValueError) as exc:
        return ValidationResult(
            is_valid=False,
            event_type=event_type,
            source_topic=source_topic,
            error_reason=f"Schema validation failed: {exc}",
            raw_payload=raw_payload,
            event_id=event_id,
        )

    return ValidationResult(
        is_valid=True,
        event_type=event_type,
        source_topic=source_topic,
        parsed=event.to_dict(),
        raw_payload=raw_payload,
        event_id=event.event_id,
    )


def validate_log_json(
    raw_payload: str, source_topic: str = "telemetry.logs"
) -> ValidationResult:
    """Parse and validate a raw log JSON record."""
    return _validate_with_schema(
        raw_payload,
        event_type="log",
        source_topic=source_topic,
        parser=LogEvent.from_dict,
        required_keys=("event_id", "timestamp", "service_name", "level", "message", "environment"),
    )


def validate_metric_json(
    raw_payload: str, source_topic: str = "telemetry.metrics"
) -> ValidationResult:
    """Parse and validate a raw metric JSON record."""
    return _validate_with_schema(
        raw_payload,
        event_type="metric",
        source_topic=source_topic,
        parser=MetricEvent.from_dict,
        required_keys=(
            "event_id",
            "timestamp",
            "service_name",
            "metric_name",
            "metric_type",
            "metric_value",
            "unit",
            "environment",
        ),
    )


def validate_trace_json(
    raw_payload: str, source_topic: str = "telemetry.traces"
) -> ValidationResult:
    """Parse and validate a raw trace span JSON record."""
    return _validate_with_schema(
        raw_payload,
        event_type="trace",
        source_topic=source_topic,
        parser=TraceEvent.from_dict,
        required_keys=(
            "event_id",
            "timestamp",
            "service_name",
            "trace_id",
            "span_id",
            "parent_span_id",
            "operation_name",
            "duration_ms",
            "status",
        ),
    )


def build_dlq_record(
    result: ValidationResult,
    failed_at: datetime | None = None,
) -> dict[str, Any]:
    """Build a structured dead-letter record preserving failure context."""
    ts = failed_at if failed_at is not None else datetime.now(timezone.utc)
    return {
        "event_id": result.event_id,
        "event_type": result.event_type,
        "source_topic": result.source_topic,
        "error_reason": result.error_reason or "Unknown validation error",
        "failed_at": ts.astimezone(timezone.utc).isoformat(),
        "raw_payload": result.raw_payload,
    }

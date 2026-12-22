"""Structured schema definition for distributed trace span events."""

from __future__ import annotations

import json
import math
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any

TRACE_STATUSES: tuple[str, ...] = ("OK", "ERROR")


def _validate_non_empty(field_name: str, value: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field_name} must be a non-empty string")
    return value


def _validate_uuid(field_name: str, value: str) -> None:
    _validate_non_empty(field_name, value)
    try:
        uuid.UUID(value)
    except ValueError as exc:
        raise ValueError(f"{field_name} must be a valid UUID string, got {value!r}") from exc


def _validate_utc_datetime(value: datetime) -> datetime:
    if not isinstance(value, datetime):
        raise ValueError("timestamp must be a datetime instance")
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("timestamp must be timezone-aware (UTC)")
    if value.utcoffset() != timedelta(0):
        raise ValueError("timestamp must be in UTC (offset +00:00)")
    return value


def _validate_hex_id(field_name: str, value: str, expected_length: int) -> None:
    if not isinstance(value, str) or len(value) != expected_length:
        raise ValueError(
            f"{field_name} must be a {expected_length}-character hex string, got {value!r}"
        )
    try:
        int(value, 16)
    except ValueError as exc:
        raise ValueError(
            f"{field_name} must contain only hexadecimal characters, got {value!r}"
        ) from exc


def _parse_utc_timestamp(value: str | datetime) -> datetime:
    if isinstance(value, datetime):
        return _validate_utc_datetime(value)
    if not isinstance(value, str):
        raise ValueError("timestamp must be an ISO-8601 UTC string or datetime")
    normalized = value[:-1] + "+00:00" if value.endswith("Z") else value
    parsed = datetime.fromisoformat(normalized)
    return _validate_utc_datetime(parsed).astimezone(timezone.utc)


@dataclass(frozen=True)
class TraceEvent:
    """Represents a single span within a distributed trace."""

    event_id: str
    timestamp: datetime
    service_name: str
    trace_id: str
    span_id: str
    parent_span_id: str | None
    operation_name: str
    duration_ms: int | float
    status: str
    attributes: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        _validate_uuid("event_id", self.event_id)
        _validate_utc_datetime(self.timestamp)
        _validate_non_empty("service_name", self.service_name)
        _validate_hex_id("trace_id", self.trace_id, 32)
        _validate_hex_id("span_id", self.span_id, 16)
        if self.parent_span_id is not None:
            _validate_hex_id("parent_span_id", self.parent_span_id, 16)
            if self.parent_span_id == self.span_id:
                raise ValueError("parent_span_id must not equal span_id")
        _validate_non_empty("operation_name", self.operation_name)
        if isinstance(self.duration_ms, bool) or not isinstance(
            self.duration_ms, (int, float)
        ):
            raise ValueError(
                f"duration_ms must be a numeric value, got {type(self.duration_ms).__name__}"
            )
        if not math.isfinite(self.duration_ms) or self.duration_ms < 0:
            raise ValueError(
                f"duration_ms must be a finite non-negative number, got {self.duration_ms!r}"
            )
        if self.status not in TRACE_STATUSES:
            raise ValueError(
                f"status must be one of {TRACE_STATUSES}, got {self.status!r}"
            )
        if not isinstance(self.attributes, dict):
            raise ValueError("attributes must be a dictionary")
        json.dumps(self.attributes, allow_nan=False)

    def to_dict(self) -> dict[str, Any]:
        """Convert the trace event to a JSON-serializable dictionary."""
        return {
            "event_id": self.event_id,
            "timestamp": self.timestamp.astimezone(timezone.utc).isoformat(),
            "service_name": self.service_name,
            "trace_id": self.trace_id,
            "span_id": self.span_id,
            "parent_span_id": self.parent_span_id,
            "operation_name": self.operation_name,
            "duration_ms": self.duration_ms,
            "status": self.status,
            "attributes": self.attributes,
        }

    def to_json(self) -> str:
        """Serialize the trace event to a UTF-8 safe JSON string."""
        return json.dumps(self.to_dict(), allow_nan=False)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> TraceEvent:
        """Deserialize and validate a trace event from a dictionary."""
        return cls(
            event_id=data["event_id"],
            timestamp=_parse_utc_timestamp(data["timestamp"]),
            service_name=data["service_name"],
            trace_id=data["trace_id"],
            span_id=data["span_id"],
            parent_span_id=data.get("parent_span_id"),
            operation_name=data["operation_name"],
            duration_ms=data["duration_ms"],
            status=data["status"],
            attributes=data.get("attributes", {}),
        )

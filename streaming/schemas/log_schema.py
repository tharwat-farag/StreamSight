"""Structured schema definition for application log telemetry events."""

from __future__ import annotations

import json
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any

LOG_LEVELS: tuple[str, ...] = ("DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL")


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


def _validate_hex_id(field_name: str, value: str | None, expected_length: int) -> None:
    if value is None:
        return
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
class LogEvent:
    """Represents a single structured application log event."""

    event_id: str
    timestamp: datetime
    service_name: str
    level: str
    message: str
    environment: str
    trace_id: str | None = None
    span_id: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        _validate_uuid("event_id", self.event_id)
        _validate_utc_datetime(self.timestamp)
        _validate_non_empty("service_name", self.service_name)
        _validate_non_empty("message", self.message)
        _validate_non_empty("environment", self.environment)
        if self.level not in LOG_LEVELS:
            raise ValueError(
                f"level must be one of {LOG_LEVELS}, got {self.level!r}"
            )
        _validate_hex_id("trace_id", self.trace_id, 32)
        _validate_hex_id("span_id", self.span_id, 16)
        if not isinstance(self.metadata, dict):
            raise ValueError("metadata must be a dictionary")
        # Ensure metadata is strictly JSON-serializable.
        json.dumps(self.metadata, allow_nan=False)

    def to_dict(self) -> dict[str, Any]:
        """Convert the log event to a JSON-serializable dictionary."""
        return {
            "event_id": self.event_id,
            "timestamp": self.timestamp.astimezone(timezone.utc).isoformat(),
            "service_name": self.service_name,
            "level": self.level,
            "message": self.message,
            "environment": self.environment,
            "trace_id": self.trace_id,
            "span_id": self.span_id,
            "metadata": self.metadata,
        }

    def to_json(self) -> str:
        """Serialize the log event to a UTF-8 safe JSON string."""
        return json.dumps(self.to_dict(), allow_nan=False)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> LogEvent:
        """Deserialize and validate a log event from a dictionary."""
        return cls(
            event_id=data["event_id"],
            timestamp=_parse_utc_timestamp(data["timestamp"]),
            service_name=data["service_name"],
            level=data["level"],
            message=data["message"],
            environment=data["environment"],
            trace_id=data.get("trace_id"),
            span_id=data.get("span_id"),
            metadata=data.get("metadata", {}),
        )

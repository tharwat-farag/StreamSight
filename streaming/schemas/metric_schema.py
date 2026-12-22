"""Structured schema definition for metric telemetry events."""

from __future__ import annotations

import json
import math
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any

METRIC_TYPES: tuple[str, ...] = ("Counter", "Gauge", "Histogram")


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


def _parse_utc_timestamp(value: str | datetime) -> datetime:
    if isinstance(value, datetime):
        return _validate_utc_datetime(value)
    if not isinstance(value, str):
        raise ValueError("timestamp must be an ISO-8601 UTC string or datetime")
    normalized = value[:-1] + "+00:00" if value.endswith("Z") else value
    parsed = datetime.fromisoformat(normalized)
    return _validate_utc_datetime(parsed).astimezone(timezone.utc)


@dataclass(frozen=True)
class MetricEvent:
    """Represents a single system or application metric observation."""

    event_id: str
    timestamp: datetime
    service_name: str
    metric_name: str
    metric_type: str
    metric_value: int | float
    unit: str
    environment: str
    labels: dict[str, str] = field(default_factory=dict)

    def __post_init__(self) -> None:
        _validate_uuid("event_id", self.event_id)
        _validate_utc_datetime(self.timestamp)
        _validate_non_empty("service_name", self.service_name)
        _validate_non_empty("metric_name", self.metric_name)
        _validate_non_empty("unit", self.unit)
        _validate_non_empty("environment", self.environment)
        if self.metric_type not in METRIC_TYPES:
            raise ValueError(
                f"metric_type must be one of {METRIC_TYPES}, got {self.metric_type!r}"
            )
        if isinstance(self.metric_value, bool) or not isinstance(
            self.metric_value, (int, float)
        ):
            raise ValueError(
                f"metric_value must be a numeric value, got {type(self.metric_value).__name__}"
            )
        if not math.isfinite(self.metric_value):
            raise ValueError(
                f"metric_value must be a finite number, got {self.metric_value!r}"
            )
        if self.metric_type in ("Counter", "Histogram") and self.metric_value < 0:
            raise ValueError(
                f"metric_value for {self.metric_type} must be non-negative, got {self.metric_value}"
            )
        if not isinstance(self.labels, dict):
            raise ValueError("labels must be a dictionary")
        for key, val in self.labels.items():
            if not isinstance(key, str) or not isinstance(val, str):
                raise ValueError("labels keys and values must be strings")

    def to_dict(self) -> dict[str, Any]:
        """Convert the metric event to a JSON-serializable dictionary."""
        return {
            "event_id": self.event_id,
            "timestamp": self.timestamp.astimezone(timezone.utc).isoformat(),
            "service_name": self.service_name,
            "metric_name": self.metric_name,
            "metric_type": self.metric_type,
            "metric_value": self.metric_value,
            "unit": self.unit,
            "environment": self.environment,
            "labels": self.labels,
        }

    def to_json(self) -> str:
        """Serialize the metric event to a UTF-8 safe JSON string."""
        return json.dumps(self.to_dict(), allow_nan=False)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> MetricEvent:
        """Deserialize and validate a metric event from a dictionary."""
        return cls(
            event_id=data["event_id"],
            timestamp=_parse_utc_timestamp(data["timestamp"]),
            service_name=data["service_name"],
            metric_name=data["metric_name"],
            metric_type=data["metric_type"],
            metric_value=data["metric_value"],
            unit=data["unit"],
            environment=data["environment"],
            labels=data.get("labels", {}),
        )

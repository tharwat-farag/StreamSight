"""Deterministic event identity and deduplication helpers for all six stream types."""

from __future__ import annotations

import hashlib
from typing import Any

from reliability.metrics import ReliabilityMetrics


def _normalize_ts_key(value: Any) -> str:
    if hasattr(value, "isoformat"):
        return str(value.isoformat())
    return str(value)


def compute_event_identity(stream_name: str, record: dict[str, Any]) -> str:
    """Compute a deterministic identity key using only existing schema fields.

    - ``logs``, ``metrics``, ``traces``: exact ``event_id``.
    - ``log_aggregates``: SHA-256 of ``(stream, service_name, window_start, window_end)``.
    - ``metric_aggregates``: SHA-256 of ``(stream, service_name, metric_name, metric_type, window_start, window_end)``.
    - ``trace_aggregates``: SHA-256 of ``(stream, service_name, window_start, window_end)``.
    """
    if stream_name in ("logs", "metrics", "traces"):
        event_id = record.get("event_id")
        if not isinstance(event_id, str) or not event_id.strip():
            raise ValueError(f"Missing event_id for stream={stream_name}")
        return event_id.strip()

    if stream_name == "log_aggregates":
        parts = (
            stream_name,
            str(record["service_name"]),
            _normalize_ts_key(record["window_start"]),
            _normalize_ts_key(record["window_end"]),
        )
    elif stream_name == "metric_aggregates":
        parts = (
            stream_name,
            str(record["service_name"]),
            str(record["metric_name"]),
            str(record["metric_type"]),
            _normalize_ts_key(record["window_start"]),
            _normalize_ts_key(record["window_end"]),
        )
    elif stream_name == "trace_aggregates":
        parts = (
            stream_name,
            str(record["service_name"]),
            _normalize_ts_key(record["window_start"]),
            _normalize_ts_key(record["window_end"]),
        )
    else:
        raise ValueError(f"Unsupported stream_name: {stream_name!r}")

    digest = hashlib.sha256("|".join(parts).encode("utf-8")).hexdigest()
    return f"agg-{stream_name}-{digest}"


class Deduplicator:
    """In-memory bounded deduplicator tracking seen identities across batches."""

    def __init__(self, metrics: ReliabilityMetrics | None = None) -> None:
        self._seen: set[str] = set()
        self._metrics = metrics

    @property
    def duplicate_count(self) -> int:
        return self._metrics.events_duplicate_total if self._metrics is not None else 0

    def filter_unique(
        self,
        stream_name: str,
        records: list[dict[str, Any]],
    ) -> tuple[list[dict[str, Any]], list[str]]:
        """Split records into unique entries and detected duplicate identity keys."""
        unique: list[dict[str, Any]] = []
        duplicates: list[str] = []
        for record in records:
            identity = compute_event_identity(stream_name, record)
            if identity in self._seen:
                duplicates.append(identity)
                if self._metrics is not None:
                    self._metrics.events_duplicate_total += 1
                continue
            self._seen.add(identity)
            unique.append(record)
        return unique, duplicates

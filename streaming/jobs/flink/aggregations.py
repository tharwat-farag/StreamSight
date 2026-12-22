"""Windowed aggregation functions for logs, metrics, and distributed traces."""

from __future__ import annotations

from collections import Counter
from datetime import datetime, timezone
from typing import Any


def _ms_to_utc_iso(epoch_ms: int) -> str:
    return datetime.fromtimestamp(epoch_ms / 1000.0, tz=timezone.utc).isoformat()


def aggregate_logs(
    window_start_ms: int,
    window_end_ms: int,
    service_name: str,
    events: list[dict[str, Any]],
) -> dict[str, Any]:
    """Compute per-service log counts and error counts for an event-time window."""
    level_counts: Counter[str] = Counter()
    for event in events:
        level_counts[str(event["level"]).upper()] += 1

    total_count = len(events)
    error_count = level_counts.get("ERROR", 0) + level_counts.get("CRITICAL", 0)
    return {
        "window_start": _ms_to_utc_iso(window_start_ms),
        "window_end": _ms_to_utc_iso(window_end_ms),
        "service_name": service_name,
        "total_count": total_count,
        "error_count": error_count,
        "counts_by_level": dict(sorted(level_counts.items())),
    }


def aggregate_metrics(
    window_start_ms: int,
    window_end_ms: int,
    service_name: str,
    metric_name: str,
    metric_type: str,
    unit: str,
    events: list[dict[str, Any]],
) -> dict[str, Any]:
    """Compute window stats grouped by service, metric name, and metric type.

    Counters do not compute a meaningless arithmetic average; instead ``counter_delta``
    is emitted while ``avg_value`` is ``None``.
    """
    values = [float(event["metric_value"]) for event in events]
    count = len(values)
    min_value = round(min(values), 4) if values else 0.0
    max_value = round(max(values), 4) if values else 0.0

    if metric_type == "Counter":
        avg_value: float | None = None
        counter_delta: float | None = round(max_value - min_value, 4)
    else:
        avg_value = round(sum(values) / count, 4) if count > 0 else 0.0
        counter_delta = None

    return {
        "window_start": _ms_to_utc_iso(window_start_ms),
        "window_end": _ms_to_utc_iso(window_end_ms),
        "service_name": service_name,
        "metric_name": metric_name,
        "metric_type": metric_type,
        "unit": unit,
        "observation_count": count,
        "min_value": min_value,
        "max_value": max_value,
        "avg_value": avg_value,
        "counter_delta": counter_delta,
    }


def aggregate_traces(
    window_start_ms: int,
    window_end_ms: int,
    service_name: str,
    events: list[dict[str, Any]],
) -> dict[str, Any]:
    """Compute span-level and trace-level window metrics per service.

    Distinct ``trace_id`` counts are reported separately from span counts and span
    durations so individual spans are never misreported as complete end-to-end traces.
    """
    trace_ids = {event["trace_id"] for event in events}
    durations = [float(event["duration_ms"]) for event in events]
    span_count = len(events)
    error_span_count = sum(1 for event in events if str(event["status"]).upper() == "ERROR")
    root_span_count = sum(1 for event in events if event.get("parent_span_id") is None)

    avg_span_duration = round(sum(durations) / span_count, 2) if span_count > 0 else 0.0
    max_span_duration = round(max(durations), 2) if durations else 0.0

    return {
        "window_start": _ms_to_utc_iso(window_start_ms),
        "window_end": _ms_to_utc_iso(window_end_ms),
        "service_name": service_name,
        "unique_trace_count": len(trace_ids),
        "span_count": span_count,
        "root_span_count": root_span_count,
        "error_span_count": error_span_count,
        "avg_span_duration_ms": avg_span_duration,
        "max_span_duration_ms": max_span_duration,
        "aggregation_scope": "service_window_span_and_trace_summary",
    }

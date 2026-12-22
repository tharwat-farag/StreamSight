"""Read-only DLQ inspection and error categorization utilities."""

from __future__ import annotations

import json
import uuid
from collections import Counter
from dataclasses import dataclass
from typing import Any

from confluent_kafka import Consumer

DLQ_TOPICS: tuple[str, ...] = (
    "telemetry.logs.dlq",
    "telemetry.metrics.dlq",
    "telemetry.traces.dlq",
)


def categorize_error_reason(reason: str) -> str:
    """Map a free-text DLQ error reason into a stable error category."""
    lowered = reason.lower()
    if "malformed json" in lowered:
        return "malformed_json"
    if "missing required" in lowered:
        return "missing_required_field"
    if "timezone" in lowered or "utc" in lowered or "timestamp" in lowered:
        return "invalid_timestamp"
    if "duration_ms" in lowered:
        return "invalid_duration"
    if "uuid" in lowered or "hex" in lowered or "trace_id" in lowered or "span_id" in lowered:
        return "invalid_identifier"
    if "schema validation" in lowered:
        return "schema_validation"
    if "empty" in lowered:
        return "empty_payload"
    return "other"


@dataclass(frozen=True)
class DLQInspectionReport:
    """Read-only summary of a single DLQ Kafka topic."""

    topic: str
    total_records: int
    valid_envelope_count: int
    invalid_envelope_count: int
    categories: dict[str, int]
    sample_errors: list[dict[str, Any]]


def inspect_dlq_topic(
    bootstrap_servers: str,
    topic: str,
    *,
    max_records: int = 500,
    poll_timeout: float = 0.5,
    max_idle_polls: int = 4,
) -> DLQInspectionReport:
    """Read and summarize a DLQ topic without committing offsets or modifying data."""
    consumer = Consumer(
        {
            "bootstrap.servers": bootstrap_servers,
            "group.id": f"streamsight-dlq-inspect-{uuid.uuid4().hex[:8]}",
            "auto.offset.reset": "earliest",
            "enable.auto.commit": False,
        }
    )
    consumer.subscribe([topic])

    required_keys = {"event_type", "source_topic", "error_reason", "failed_at", "raw_payload"}
    total = 0
    valid_env = 0
    invalid_env = 0
    categories: Counter[str] = Counter()
    samples: list[dict[str, Any]] = []
    idle = 0

    try:
        while total < max_records and idle < max_idle_polls:
            msg = consumer.poll(poll_timeout)
            if msg is None:
                idle += 1
                continue
            if msg.error():
                continue
            idle = 0
            total += 1
            try:
                record = json.loads(msg.value().decode("utf-8"))
            except Exception:
                invalid_env += 1
                categories["corrupt_dlq_envelope"] += 1
                continue

            if not isinstance(record, dict) or not required_keys.issubset(record.keys()):
                invalid_env += 1
                categories["incomplete_dlq_envelope"] += 1
                continue

            valid_env += 1
            cat = categorize_error_reason(str(record["error_reason"]))
            categories[cat] += 1
            if len(samples) < 5:
                samples.append(
                    {
                        "event_id": record.get("event_id"),
                        "source_topic": record.get("source_topic"),
                        "category": cat,
                        "error_reason": record.get("error_reason"),
                        "failed_at": record.get("failed_at"),
                    }
                )
    finally:
        consumer.close()

    return DLQInspectionReport(
        topic=topic,
        total_records=total,
        valid_envelope_count=valid_env,
        invalid_envelope_count=invalid_env,
        categories=dict(sorted(categories.items())),
        sample_errors=samples,
    )

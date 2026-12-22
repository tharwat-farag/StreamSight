"""Controlled replay utility for failed or corrected StreamSight events."""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Callable

from confluent_kafka import Producer

from reliability.metrics import ReliabilityMetrics

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ReplayResult:
    """Summary of a controlled replay execution."""

    attempted: int
    replayed: int
    skipped_max_attempts: int
    skipped_invalid: int
    dry_run: bool
    audit_records: list[dict[str, Any]]


def build_replay_payload(
    original_event: dict[str, Any],
    *,
    attempt: int,
    replay_reason: str,
    replayed_at: datetime | None = None,
) -> dict[str, Any]:
    """Attach audit metadata without altering original ``event_id`` or ``timestamp``."""
    ts = (replayed_at or datetime.now(timezone.utc)).astimezone(timezone.utc).isoformat()
    payload = dict(original_event)
    payload["_replay_metadata"] = {
        "replayed": True,
        "replay_attempt": attempt,
        "replay_reason": replay_reason,
        "replayed_at": ts,
    }
    return payload


def replay_events(
    events: list[dict[str, Any]],
    *,
    target_topic: str,
    replay_reason: str,
    producer: Producer | None = None,
    bootstrap_servers: str | None = None,
    max_replay_attempts: int = 3,
    dry_run: bool = False,
    metrics: ReliabilityMetrics | None = None,
    key_fn: Callable[[dict[str, Any]], str | None] | None = None,
) -> ReplayResult:
    """Replay selected events to ``target_topic`` while preventing infinite replay loops."""
    owns_producer = False
    active_producer = producer
    if not dry_run and active_producer is None:
        if not bootstrap_servers:
            raise ValueError("bootstrap_servers or producer must be supplied when dry_run=False")
        active_producer = Producer({"bootstrap.servers": bootstrap_servers, "acks": "all"})
        owns_producer = True

    replayed = 0
    skipped_max = 0
    skipped_invalid = 0
    audit: list[dict[str, Any]] = []

    try:
        for raw_event in events:
            if not isinstance(raw_event, dict) or not raw_event.get("event_id"):
                skipped_invalid += 1
                continue

            prior_meta = raw_event.get("_replay_metadata")
            prior_attempts = (
                int(prior_meta.get("replay_attempt", 0))
                if isinstance(prior_meta, dict)
                else 0
            )
            if prior_attempts >= max_replay_attempts:
                skipped_max += 1
                logger.warning(
                    "Skipping replay for event_id=%s: reached max_replay_attempts=%d",
                    raw_event.get("event_id"),
                    max_replay_attempts,
                )
                continue

            next_attempt = prior_attempts + 1
            enriched = build_replay_payload(
                raw_event,
                attempt=next_attempt,
                replay_reason=replay_reason,
            )

            key_value = key_fn(raw_event) if key_fn is not None else str(raw_event["event_id"])
            if not dry_run and active_producer is not None:
                active_producer.produce(
                    topic=target_topic,
                    key=key_value.encode("utf-8") if key_value else None,
                    value=json.dumps(enriched, allow_nan=False).encode("utf-8"),
                )
                active_producer.poll(0)

            replayed += 1
            if metrics is not None:
                metrics.replayed_events_total += 1
            audit.append(
                {
                    "event_id": raw_event["event_id"],
                    "target_topic": target_topic,
                    "replay_attempt": next_attempt,
                    "dry_run": dry_run,
                    "timestamp": raw_event.get("timestamp"),
                }
            )

        if not dry_run and active_producer is not None:
            remaining = active_producer.flush(10.0)
            if remaining > 0:
                raise RuntimeError(f"Replay flush timed out with {remaining} undelivered event(s)")
    finally:
        if owns_producer and active_producer is not None:
            active_producer.flush(5.0)

    return ReplayResult(
        attempted=len(events),
        replayed=replayed,
        skipped_max_attempts=skipped_max,
        skipped_invalid=skipped_invalid,
        dry_run=dry_run,
        audit_records=audit,
    )

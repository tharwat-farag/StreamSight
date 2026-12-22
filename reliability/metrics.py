"""Structured reliability metrics collector for StreamSight."""

from __future__ import annotations

import json
import logging
from dataclasses import asdict, dataclass

logger = logging.getLogger(__name__)


@dataclass
class ReliabilityMetrics:
    """Counters tracking validation, deduplication, retry, DLQ, replay, and storage health."""

    events_received_total: int = 0
    events_valid_total: int = 0
    events_invalid_total: int = 0
    events_duplicate_total: int = 0
    retry_attempts_total: int = 0
    retry_failures_total: int = 0
    dlq_events_total: int = 0
    replayed_events_total: int = 0
    clickhouse_write_failures_total: int = 0
    iceberg_write_failures_total: int = 0
    partial_storage_failures_total: int = 0
    successful_offset_commits_total: int = 0
    reconciliation_missing_events_total: int = 0

    def to_dict(self) -> dict[str, int]:
        """Return a plain dictionary snapshot of all metric counters."""
        return asdict(self)

    def emit_log(self, event: str = "reliability_metrics_snapshot") -> None:
        """Log metrics as a single structured JSON log line."""
        logger.info(json.dumps({"event": event, "metrics": self.to_dict()}, sort_keys=True))

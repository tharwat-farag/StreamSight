"""Idempotent dual-storage coordinator and bounded failure simulation harness.

Implements Scenarios A, B, C, and D using ``IngestionIdempotencyStore`` so retries
skip already-acknowledged sinks and Kafka offsets are committed ONLY after BOTH
ClickHouse and Iceberg succeed.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any, Protocol

from reliability.deduplication import compute_event_identity
from reliability.idempotency import IngestionIdempotencyStore
from reliability.metrics import ReliabilityMetrics
from reliability.retry import RetryPolicy

logger = logging.getLogger(__name__)


class SinkWriter(Protocol):
    def write_batch(self, stream_name: str, rows: list[dict[str, Any]]) -> int: ...


@dataclass(frozen=True)
class DualWriteAttemptResult:
    """Outcome of a single idempotent dual-storage write attempt."""

    clickhouse_written: int
    clickhouse_skipped: int
    iceberg_written: int
    iceberg_skipped: int
    both_succeeded: bool
    offset_committed: bool


class IdempotentDualStorageCoordinator:
    """Coordinates idempotent ClickHouse + Iceberg writes backed by a SQLite ledger."""

    def __init__(
        self,
        clickhouse_writer: SinkWriter,
        iceberg_writer: SinkWriter,
        idempotency_store: IngestionIdempotencyStore,
        *,
        retry_policy: RetryPolicy | None = None,
        metrics: ReliabilityMetrics | None = None,
    ) -> None:
        self._ch_writer = clickhouse_writer
        self._ice_writer = iceberg_writer
        self._store = idempotency_store
        self._retry = retry_policy or RetryPolicy(max_attempts=2, initial_backoff_seconds=0.01, max_backoff_seconds=0.05)
        self._metrics = metrics or ReliabilityMetrics()

    def write_and_commit(
        self,
        stream_name: str,
        records: list[dict[str, Any]],
        *,
        commit_fn: Any | None = None,
    ) -> DualWriteAttemptResult:
        """Persist ``records`` to both sinks skipping already-recorded identities."""
        self._metrics.events_received_total += len(records)
        all_keys = [compute_event_identity(stream_name, r) for r in records]

        ch_pending, ch_skipped = self._store.filter_pending_for_sink(
            stream_name, records, "clickhouse", metrics=self._metrics
        )
        ch_written = 0
        ch_ok = False
        try:
            if ch_pending:
                ch_keys = [compute_event_identity(stream_name, r) for r in ch_pending]
                ch_written = self._retry.execute(
                    f"clickhouse:{stream_name}",
                    lambda: self._ch_writer.write_batch(stream_name, ch_pending),
                    metrics=self._metrics,
                )
                self._store.mark_sink_written(stream_name, ch_keys, "clickhouse")
            ch_ok = True
        except Exception as exc:
            self._metrics.clickhouse_write_failures_total += 1
            logger.error("ClickHouse sink failed for stream=%s: %s", stream_name, exc)

        ice_pending, ice_skipped = self._store.filter_pending_for_sink(
            stream_name, records, "iceberg", metrics=self._metrics
        )
        ice_written = 0
        ice_ok = False
        try:
            if ice_pending:
                ice_keys = [compute_event_identity(stream_name, r) for r in ice_pending]
                ice_written = self._retry.execute(
                    f"iceberg:{stream_name}",
                    lambda: self._ice_writer.write_batch(stream_name, ice_pending),
                    metrics=self._metrics,
                )
                self._store.mark_sink_written(stream_name, ice_keys, "iceberg")
            ice_ok = True
        except Exception as exc:
            self._metrics.iceberg_write_failures_total += 1
            logger.error("Iceberg sink failed for stream=%s: %s", stream_name, exc)

        both_ok = ch_ok and ice_ok
        if ch_ok != ice_ok:
            self._metrics.partial_storage_failures_total += 1

        committed = False
        if both_ok:
            if commit_fn is not None:
                commit_fn()
            self._store.mark_committed(stream_name, all_keys)
            self._metrics.successful_offset_commits_total += 1
            committed = True

        return DualWriteAttemptResult(
            clickhouse_written=ch_written,
            clickhouse_skipped=len(ch_skipped),
            iceberg_written=ice_written,
            iceberg_skipped=len(ice_skipped),
            both_succeeded=both_ok,
            offset_committed=committed,
        )

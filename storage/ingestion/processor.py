"""Dual-storage batch processor coordinating ClickHouse and Apache Iceberg writes."""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any, Protocol

from storage.schemas.mappings import MappingError, map_stream_payload

logger = logging.getLogger(__name__)


class BatchWriter(Protocol):
    """Protocol implemented by ClickHouseWriter and IcebergWriter."""

    def write_batch(self, stream_name: str, rows: list[dict[str, Any]]) -> int: ...


class DualStorageWriteError(RuntimeError):
    """Raised when one or both storage backends fail to persist a batch."""

    def __init__(
        self,
        message: str,
        *,
        stream_name: str,
        clickhouse_succeeded: bool,
        iceberg_succeeded: bool,
        cause: Exception,
    ) -> None:
        super().__init__(message)
        self.stream_name = stream_name
        self.clickhouse_succeeded = clickhouse_succeeded
        self.iceberg_succeeded = iceberg_succeeded
        self.cause = cause


def deduplicate_batch_rows(stream_name: str, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Remove duplicate ``event_id`` entries within a single processed-event batch.

    For aggregate streams (no ``event_id``), rows are preserved in full.
    """
    if stream_name not in ("logs", "metrics", "traces"):
        return rows

    seen: set[str] = set()
    unique: list[dict[str, Any]] = []
    for row in rows:
        event_id = row.get("event_id")
        if event_id in seen:
            continue
        if isinstance(event_id, str):
            seen.add(event_id)
        unique.append(row)
    return unique


class DualStorageProcessor:
    """Maps and persists telemetry batches to both ClickHouse and Iceberg.

    Guarantees that ``write_batch`` succeeds only when BOTH ClickHouse and Iceberg
    complete successfully so callers only commit Kafka offsets after dual persistence.
    Delivery semantics are AT_LEAST_ONCE: if the first sink succeeds and the second
    fails, offsets remain uncommitted and replaying the batch may insert duplicates
    in the first sink until downstream analytical deduplication is applied.
    """

    def __init__(
        self,
        clickhouse_writer: BatchWriter,
        iceberg_writer: BatchWriter,
    ) -> None:
        self._clickhouse_writer = clickhouse_writer
        self._iceberg_writer = iceberg_writer
        self.written_clickhouse = 0
        self.written_iceberg = 0
        self.mapping_error_count = 0
        self.partial_failure_count = 0
        self.failed_batch_count = 0
        self.last_success_at: datetime | None = None

    def parse_record(self, stream_name: str, raw_payload: str | bytes) -> dict[str, Any] | None:
        """Map a raw Kafka message payload, tracking malformed record errors."""
        try:
            return map_stream_payload(stream_name, raw_payload)
        except MappingError as exc:
            self.mapping_error_count += 1
            logger.error(
                "Failed to map Kafka record for stream=%s: %s",
                stream_name,
                exc,
            )
            return None

    def write_batch(self, stream_name: str, rows: list[dict[str, Any]]) -> tuple[int, int]:
        """Write a batch to ClickHouse and Iceberg; raise on any partial or total failure."""
        if not rows:
            return (0, 0)

        deduped = deduplicate_batch_rows(stream_name, rows)
        ch_ok = False
        ice_ok = False
        ch_written = 0
        ice_written = 0

        try:
            ch_written = self._clickhouse_writer.write_batch(stream_name, deduped)
            ch_ok = True
        except Exception as exc:
            self.failed_batch_count += 1
            logger.error(
                "ClickHouse write failed for stream=%s (rows=%d): %s; aborting batch without committing offsets",
                stream_name,
                len(deduped),
                exc,
            )
            raise DualStorageWriteError(
                f"ClickHouse write failed for stream={stream_name}",
                stream_name=stream_name,
                clickhouse_succeeded=False,
                iceberg_succeeded=False,
                cause=exc,
            ) from exc

        try:
            ice_written = self._iceberg_writer.write_batch(stream_name, deduped)
            ice_ok = True
        except Exception as exc:
            self.failed_batch_count += 1
            self.partial_failure_count += 1
            logger.error(
                "Partial dual-storage failure for stream=%s: ClickHouse wrote %d row(s) "
                "but Iceberg failed: %s; Kafka offsets MUST NOT be committed",
                stream_name,
                ch_written,
                exc,
            )
            raise DualStorageWriteError(
                f"Partial write failure for stream={stream_name}: ClickHouse succeeded, Iceberg failed",
                stream_name=stream_name,
                clickhouse_succeeded=ch_ok,
                iceberg_succeeded=ice_ok,
                cause=exc,
            ) from exc

        self.written_clickhouse += ch_written
        self.written_iceberg += ice_written
        self.last_success_at = datetime.now(timezone.utc)
        return (ch_written, ice_written)

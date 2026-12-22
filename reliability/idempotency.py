"""Persistent SQLite idempotency ledger for safe AT_LEAST_ONCE dual-storage writes.

Tracks per-event sink acknowledgements (``clickhouse_written``, ``iceberg_written``,
``committed``) so retries after partial failures skip the already-succeeded sink.

NOTE: SQLite is intended for single-writer local development. Use a relational
database (e.g., PostgreSQL) for multi-writer production idempotency tracking.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from reliability.deduplication import compute_event_identity
from reliability.metrics import ReliabilityMetrics


@dataclass(frozen=True)
class SinkWriteStatus:
    """Recorded persistence state for a single event identity across both sinks."""

    stream_name: str
    identity_key: str
    clickhouse_written: bool
    iceberg_written: bool
    committed: bool


class IngestionIdempotencyStore:
    """Persists per-sink write status in SQLite to prevent duplicate writes on retry."""

    def __init__(self, db_path: str | Path) -> None:
        self._db_path = str(db_path)
        if self._db_path != ":memory:":
            Path(self._db_path).expanduser().resolve().parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(self._db_path)
        self._init_schema()

    def _init_schema(self) -> None:
        self._conn.execute(
            """
            CREATE TABLE IF NOT EXISTS ingestion_idempotency (
                stream_name TEXT NOT NULL,
                identity_key TEXT NOT NULL,
                clickhouse_written INTEGER NOT NULL DEFAULT 0,
                iceberg_written INTEGER NOT NULL DEFAULT 0,
                committed INTEGER NOT NULL DEFAULT 0,
                updated_at TEXT NOT NULL,
                PRIMARY KEY (stream_name, identity_key)
            )
            """
        )
        self._conn.commit()

    def get_status(self, stream_name: str, identity_key: str) -> SinkWriteStatus | None:
        row = self._conn.execute(
            """
            SELECT stream_name, identity_key, clickhouse_written, iceberg_written, committed
            FROM ingestion_idempotency
            WHERE stream_name = ? AND identity_key = ?
            """,
            (stream_name, identity_key),
        ).fetchone()
        if row is None:
            return None
        return SinkWriteStatus(
            stream_name=row[0],
            identity_key=row[1],
            clickhouse_written=bool(row[2]),
            iceberg_written=bool(row[3]),
            committed=bool(row[4]),
        )

    def filter_pending_for_sink(
        self,
        stream_name: str,
        records: list[dict[str, Any]],
        sink: str,
        *,
        metrics: ReliabilityMetrics | None = None,
    ) -> tuple[list[dict[str, Any]], list[str]]:
        """Return only records not yet recorded as written to ``sink``."""
        if sink not in ("clickhouse", "iceberg"):
            raise ValueError(f"Unsupported sink name: {sink!r}")

        pending: list[dict[str, Any]] = []
        skipped: list[str] = []
        seen_in_batch: set[str] = set()

        for record in records:
            key = compute_event_identity(stream_name, record)
            if key in seen_in_batch:
                skipped.append(key)
                if metrics is not None:
                    metrics.events_duplicate_total += 1
                continue
            seen_in_batch.add(key)

            status = self.get_status(stream_name, key)
            already = (
                status is not None
                and (status.clickhouse_written if sink == "clickhouse" else status.iceberg_written)
            )
            if already:
                skipped.append(key)
                if metrics is not None:
                    metrics.events_duplicate_total += 1
            else:
                pending.append(record)

        return pending, skipped

    def mark_sink_written(
        self,
        stream_name: str,
        identity_keys: list[str],
        sink: str,
    ) -> None:
        if not identity_keys:
            return
        if sink not in ("clickhouse", "iceberg"):
            raise ValueError(f"Unsupported sink name: {sink!r}")
        now = datetime.now(timezone.utc).isoformat()
        col = "clickhouse_written" if sink == "clickhouse" else "iceberg_written"
        self._conn.executemany(
            f"""
            INSERT INTO ingestion_idempotency (stream_name, identity_key, {col}, updated_at)
            VALUES (?, ?, 1, ?)
            ON CONFLICT(stream_name, identity_key) DO UPDATE SET
                {col} = 1,
                updated_at = excluded.updated_at
            """,
            [(stream_name, key, now) for key in identity_keys],
        )
        self._conn.commit()

    def mark_committed(self, stream_name: str, identity_keys: list[str]) -> None:
        if not identity_keys:
            return
        now = datetime.now(timezone.utc).isoformat()
        self._conn.executemany(
            """
            UPDATE ingestion_idempotency
            SET committed = 1, updated_at = ?
            WHERE stream_name = ? AND identity_key = ?
            """,
            [(now, stream_name, key) for key in identity_keys],
        )
        self._conn.commit()

    def close(self) -> None:
        self._conn.close()

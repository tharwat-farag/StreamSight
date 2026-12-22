"""Record-level reconciliation across expected IDs, ClickHouse, and Apache Iceberg."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from typing import Any

from reliability.metrics import ReliabilityMetrics


@dataclass(frozen=True)
class ReconciliationResult:
    """Identity-level reconciliation summary for a single telemetry stream."""

    stream_name: str
    expected_unique: int
    clickhouse_unique: int
    iceberg_unique: int
    clickhouse_duplicates: int
    iceberg_duplicates: int
    missing_in_clickhouse: tuple[str, ...]
    missing_in_iceberg: tuple[str, ...]

    @property
    def is_complete(self) -> bool:
        return not self.missing_in_clickhouse and not self.missing_in_iceberg


def reconcile_id_lists(
    stream_name: str,
    expected_ids: set[str],
    clickhouse_ids: list[str],
    iceberg_ids: list[str],
    *,
    metrics: ReliabilityMetrics | None = None,
) -> ReconciliationResult:
    """Compare expected unique IDs against actual read-back ID lists from both stores."""
    ch_counts = Counter(clickhouse_ids)
    ice_counts = Counter(iceberg_ids)

    ch_matching = set(ch_counts.keys()) & expected_ids
    ice_matching = set(ice_counts.keys()) & expected_ids

    ch_dups = sum(max(0, c - 1) for eid, c in ch_counts.items() if eid in expected_ids)
    ice_dups = sum(max(0, c - 1) for eid, c in ice_counts.items() if eid in expected_ids)

    missing_ch = tuple(sorted(expected_ids - ch_matching))
    missing_ice = tuple(sorted(expected_ids - ice_matching))

    if metrics is not None:
        metrics.reconciliation_missing_events_total += len(set(missing_ch) | set(missing_ice))

    return ReconciliationResult(
        stream_name=stream_name,
        expected_unique=len(expected_ids),
        clickhouse_unique=len(ch_matching),
        iceberg_unique=len(ice_matching),
        clickhouse_duplicates=ch_dups,
        iceberg_duplicates=ice_dups,
        missing_in_clickhouse=missing_ch,
        missing_in_iceberg=missing_ice,
    )


def reconcile_live_storage(
    ch_client: Any,
    iceberg_catalog: Any,
    *,
    database: str,
    namespace: str,
    stream_name: str,
    expected_ids: set[str],
    metrics: ReliabilityMetrics | None = None,
) -> ReconciliationResult:
    """Query live ClickHouse and Iceberg tables and reconcile ``expected_ids``."""
    if not expected_ids:
        return reconcile_id_lists(stream_name, set(), [], [], metrics=metrics)

    placeholders = ",".join(f"'{eid}'" for eid in sorted(expected_ids))
    ch_rows = ch_client.query(
        f"SELECT event_id FROM {database}.{stream_name} WHERE event_id IN ({placeholders})"
    ).result_rows
    ch_ids = [row[0] for row in ch_rows]

    ice_table = iceberg_catalog.load_table(f"{namespace}.{stream_name}").scan().to_arrow()
    ice_ids = [eid for eid in ice_table.column("event_id").to_pylist() if eid in expected_ids]

    return reconcile_id_lists(
        stream_name,
        expected_ids,
        ch_ids,
        ice_ids,
        metrics=metrics,
    )

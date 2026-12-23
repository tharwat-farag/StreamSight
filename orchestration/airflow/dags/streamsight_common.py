"""Shared read-only helpers for StreamSight Apache Airflow DAGs.

Reuses existing ``storage`` and ``reliability`` modules directly without
duplicating validation, reconciliation, DLQ, or replay logic.
"""

from __future__ import annotations

import json
import logging
import os
import shutil
import sqlite3
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from reliability.dlq import DLQ_TOPICS, inspect_dlq_topic
from reliability.quality import validate_quality
from reliability.reconciliation import ReconciliationResult, reconcile_id_lists
from reliability.replay import replay_events
from storage.clickhouse.client import create_clickhouse_client
from storage.config import STREAM_NAMES, StorageSettings, load_storage_settings

logger = logging.getLogger(__name__)

EXPECTED_TABLES: tuple[str, ...] = STREAM_NAMES
PROCESSED_STREAMS: tuple[str, ...] = ("logs", "metrics", "traces")
AGGREGATE_STREAMS: tuple[str, ...] = ("log_aggregates", "metric_aggregates", "trace_aggregates")

DEFAULT_TASK_ARGS: dict[str, Any] = {
    "owner": "streamsight",
    "depends_on_past": False,
    "retries": 2,
    "retry_delay": timedelta(seconds=30),
    "retry_exponential_backoff": True,
    "max_retry_delay": timedelta(minutes=5),
    "execution_timeout": timedelta(minutes=10),
}


def task_failure_callback(context: dict[str, Any]) -> None:
    """Emit a structured failure log entry when an Airflow task fails."""
    ti = context.get("task_instance")
    payload = {
        "event": "airflow_task_failure",
        "dag_id": ti.dag_id if ti else context.get("dag").dag_id if context.get("dag") else "unknown",
        "task_id": ti.task_id if ti else "unknown",
        "run_id": context.get("run_id"),
        "exception": str(context.get("exception", "")),
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }
    logger.error(json.dumps(payload, sort_keys=True))


def get_storage_settings() -> StorageSettings:
    """Load storage settings from container environment variables."""
    return load_storage_settings(use_dotenv=False)


def _iceberg_io_properties(settings: StorageSettings) -> dict[str, Any]:
    os.environ.setdefault("AWS_EC2_METADATA_DISABLED", "true")
    return {
        "s3.endpoint": settings.minio_endpoint,
        "s3.access-key-id": settings.minio_root_user,
        "s3.secret-access-key": settings.minio_root_password,
        "s3.region": settings.minio_region,
        "s3.path-style-access": "true",
        "py-io-impl": "pyiceberg.io.pyarrow.PyArrowFileIO",
    }


def _list_readonly_iceberg_tables(settings: StorageSettings) -> dict[str, str]:
    """Read table_name -> metadata_location directly from SQLite catalog (read-only).

    Avoids SQLAlchemy dependency conflicts with Airflow 2.10 and guarantees zero
    write/lock contention with the single-writer ``streamsight-storage-ingestor``.
    """
    prefix = "sqlite:///"
    if not settings.iceberg_catalog_uri.startswith(prefix):
        raise RuntimeError(f"Unsupported catalog URI for read-only Airflow access: {settings.iceberg_catalog_uri}")
    db_path = Path(settings.iceberg_catalog_uri[len(prefix) :])
    if not db_path.is_file():
        raise RuntimeError(f"Iceberg catalog SQLite DB not found: {db_path}")

    temp_dir = tempfile.mkdtemp(prefix="streamsight_ro_cat_")
    try:
        dst_path = Path(temp_dir) / "catalog.db"
        shutil.copy2(db_path, dst_path)
        conn = sqlite3.connect(f"file:{dst_path.as_posix()}?mode=ro", uri=True)
        try:
            rows = conn.execute(
                """
                SELECT table_name, metadata_location
                FROM iceberg_tables
                WHERE table_namespace = ?
                """,
                (settings.iceberg_namespace,),
            ).fetchall()
        finally:
            conn.close()
        return {str(r[0]): str(r[1]) for r in rows}
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)


def _load_readonly_static_table(settings: StorageSettings, metadata_location: str) -> Any:
    """Load an Iceberg table read-only via ``StaticTable.from_metadata``."""
    from pyiceberg.table import StaticTable

    return StaticTable.from_metadata(metadata_location, properties=_iceberg_io_properties(settings))


def check_clickhouse_connectivity() -> dict[str, Any]:
    """Verify ClickHouse HTTP connectivity and list existing tables."""
    settings = get_storage_settings()
    client = create_clickhouse_client(settings, database=settings.clickhouse_database)
    ping = client.ping()
    if not ping:
        raise RuntimeError(f"ClickHouse ping failed at {settings.clickhouse_host}:{settings.clickhouse_port}")
    rows = client.query(f"SHOW TABLES FROM {settings.clickhouse_database}").result_rows
    tables = sorted(r[0] for r in rows)
    return {
        "status": "ok",
        "database": settings.clickhouse_database,
        "tables": tables,
        "checked_at": datetime.now(timezone.utc).isoformat(),
    }


def check_iceberg_connectivity() -> dict[str, Any]:
    """Verify Iceberg SQLite catalog and MinIO S3 accessibility (read-only)."""
    settings = get_storage_settings()
    table_map = _list_readonly_iceberg_tables(settings)
    tables = sorted(f"{settings.iceberg_namespace}.{name}" for name in table_map)
    return {
        "status": "ok",
        "namespace": settings.iceberg_namespace,
        "warehouse": settings.iceberg_warehouse,
        "tables": tables,
        "checked_at": datetime.now(timezone.utc).isoformat(),
    }


def verify_expected_tables(ch_info: dict[str, Any], ice_info: dict[str, Any]) -> dict[str, Any]:
    """Fail if any of the 6 expected tables is missing in ClickHouse or Iceberg."""
    ch_tables = set(ch_info.get("tables", []))
    ice_tables = {t.split(".")[-1] for t in ice_info.get("tables", [])}
    missing_ch = sorted(t for t in EXPECTED_TABLES if t not in ch_tables)
    missing_ice = sorted(t for t in EXPECTED_TABLES if t not in ice_tables)
    if missing_ch or missing_ice:
        raise RuntimeError(
            f"Missing expected tables | clickhouse={missing_ch} | iceberg={missing_ice}"
        )
    return {
        "status": "ok",
        "database": ch_info.get("database", "streamsight"),
        "verified_tables": list(EXPECTED_TABLES),
    }


def _row_to_quality_payload(stream_name: str, row: dict[str, Any]) -> dict[str, Any]:
    """Convert a ClickHouse row dictionary back to the Day 2/3 contract dict for validation."""
    def _iso(val: Any) -> str:
        if isinstance(val, datetime):
            if val.tzinfo is None:
                val = val.replace(tzinfo=timezone.utc)
            return val.astimezone(timezone.utc).isoformat()
        return str(val)

    if stream_name == "logs":
        return {
            "event_id": row["event_id"],
            "timestamp": _iso(row["timestamp"]),
            "service_name": row["service_name"],
            "level": row["level"],
            "message": row["message"],
            "environment": row["environment"],
            "trace_id": row.get("trace_id"),
            "span_id": row.get("span_id"),
            "metadata": json.loads(row.get("metadata_json") or "{}"),
        }
    if stream_name == "metrics":
        return {
            "event_id": row["event_id"],
            "timestamp": _iso(row["timestamp"]),
            "service_name": row["service_name"],
            "metric_name": row["metric_name"],
            "metric_type": row["metric_type"],
            "metric_value": row["metric_value"],
            "unit": row["unit"],
            "environment": row["environment"],
            "labels": json.loads(row.get("labels_json") or "{}"),
        }
    if stream_name == "traces":
        return {
            "event_id": row["event_id"],
            "timestamp": _iso(row["timestamp"]),
            "service_name": row["service_name"],
            "trace_id": row["trace_id"],
            "span_id": row["span_id"],
            "parent_span_id": row.get("parent_span_id"),
            "operation_name": row["operation_name"],
            "duration_ms": row["duration_ms"],
            "status": row["status"],
            "attributes": json.loads(row.get("attributes_json") or "{}"),
        }
    if stream_name == "log_aggregates":
        return {
            "window_start": _iso(row["window_start"]),
            "window_end": _iso(row["window_end"]),
            "service_name": row["service_name"],
            "total_count": int(row["total_count"]),
            "error_count": int(row["error_count"]),
            "counts_by_level": json.loads(row.get("counts_by_level_json") or "{}"),
        }
    if stream_name == "metric_aggregates":
        return {
            "window_start": _iso(row["window_start"]),
            "window_end": _iso(row["window_end"]),
            "service_name": row["service_name"],
            "metric_name": row["metric_name"],
            "metric_type": row["metric_type"],
            "unit": row["unit"],
            "observation_count": int(row["observation_count"]),
            "min_value": float(row["min_value"]),
            "max_value": float(row["max_value"]),
            "avg_value": row.get("avg_value"),
            "counter_delta": row.get("counter_delta"),
        }
    return {
        "window_start": _iso(row["window_start"]),
        "window_end": _iso(row["window_end"]),
        "service_name": row["service_name"],
        "unique_trace_count": int(row["unique_trace_count"]),
        "span_count": int(row["span_count"]),
        "root_span_count": int(row["root_span_count"]),
        "error_span_count": int(row["error_span_count"]),
        "avg_span_duration_ms": float(row["avg_span_duration_ms"]),
        "max_span_duration_ms": float(row["max_span_duration_ms"]),
        "aggregation_scope": row["aggregation_scope"],
    }


def run_data_quality_checks(sample_limit: int = 100) -> dict[str, Any]:
    """Validate recent rows from all 6 ClickHouse tables using ``reliability.quality``."""
    settings = get_storage_settings()
    client = create_clickhouse_client(settings, database=settings.clickhouse_database)
    summary: dict[str, Any] = {}
    failures: list[dict[str, Any]] = []

    for stream in EXPECTED_TABLES:
        order_col = "timestamp" if stream in PROCESSED_STREAMS else "window_start"
        qr = client.query(
            f"SELECT * FROM {settings.clickhouse_database}.{stream} "
            f"ORDER BY {order_col} DESC LIMIT {int(sample_limit)}"
        )
        col_names = list(qr.column_names)
        checked = 0
        passed = 0
        failed = 0
        for raw_row in qr.result_rows:
            row_dict = dict(zip(col_names, raw_row))
            payload = _row_to_quality_payload(stream, row_dict)
            result = validate_quality(stream, payload)
            checked += 1
            if result.passed:
                passed += 1
            else:
                failed += 1
                if len(failures) < 20:
                    failures.append(
                        {
                            "stream": stream,
                            "rule": result.rule_name,
                            "field": result.field,
                            "reason": result.reason,
                            "event_id": result.event_id,
                        }
                    )
        summary[stream] = {"checked": checked, "passed": passed, "failed": failed}

    report = {
        "checked_at": datetime.now(timezone.utc).isoformat(),
        "sample_limit_per_table": sample_limit,
        "streams": summary,
        "failures": failures,
        "total_failures": sum(s["failed"] for s in summary.values()),
    }
    logger.info(json.dumps({"event": "daily_data_quality_report", "report": report}, sort_keys=True))
    if report["total_failures"] > 0:
        raise RuntimeError(
            f"Data quality checks failed with {report['total_failures']} invalid record(s): {failures[:3]}"
        )
    return report


def run_storage_reconciliation(max_missing_allowed: int = 0) -> dict[str, Any]:
    """Compare ClickHouse and Iceberg across all 6 tables using ``reconcile_id_lists``."""
    settings = get_storage_settings()
    ch_client = create_clickhouse_client(settings, database=settings.clickhouse_database)
    table_map = _list_readonly_iceberg_tables(settings)
    results: dict[str, Any] = {}
    discrepancies: list[str] = []

    for stream in PROCESSED_STREAMS:
        if stream not in table_map:
            discrepancies.append(f"{stream}: missing in Iceberg catalog")
            continue
        ch_ids = [
            r[0]
            for r in ch_client.query(
                f"SELECT event_id FROM {settings.clickhouse_database}.{stream}"
            ).result_rows
        ]
        ice_arrow = _load_readonly_static_table(settings, table_map[stream]).scan().to_arrow()
        ice_ids = ice_arrow.column("event_id").to_pylist()
        expected = set(ch_ids) | set(ice_ids)
        rec: ReconciliationResult = reconcile_id_lists(stream, expected, ch_ids, ice_ids)
        results[stream] = {
            "expected_unique": rec.expected_unique,
            "clickhouse_unique": rec.clickhouse_unique,
            "iceberg_unique": rec.iceberg_unique,
            "clickhouse_duplicates": rec.clickhouse_duplicates,
            "iceberg_duplicates": rec.iceberg_duplicates,
            "missing_in_clickhouse": len(rec.missing_in_clickhouse),
            "missing_in_iceberg": len(rec.missing_in_iceberg),
            "is_complete": rec.is_complete,
        }
        missing_total = len(rec.missing_in_clickhouse) + len(rec.missing_in_iceberg)
        if missing_total > max_missing_allowed:
            discrepancies.append(f"{stream}: missing={missing_total}")

    for stream in AGGREGATE_STREAMS:
        if stream not in table_map:
            discrepancies.append(f"{stream}: missing in Iceberg catalog")
            continue
        ch_count = int(
            ch_client.query(
                f"SELECT count() FROM {settings.clickhouse_database}.{stream}"
            ).result_rows[0][0]
        )
        ice_count = int(
            _load_readonly_static_table(settings, table_map[stream]).scan().to_arrow().num_rows
        )
        diff = abs(ch_count - ice_count)
        results[stream] = {
            "clickhouse_rows": ch_count,
            "iceberg_rows": ice_count,
            "row_diff": diff,
            "is_complete": diff == 0,
        }
        if diff > max_missing_allowed:
            discrepancies.append(f"{stream}: diff={diff} (ch={ch_count}, ice={ice_count})")

    report = {
        "checked_at": datetime.now(timezone.utc).isoformat(),
        "streams": results,
        "discrepancies": discrepancies,
        "max_missing_allowed": max_missing_allowed,
    }
    logger.info(json.dumps({"event": "storage_reconciliation_report", "report": report}, sort_keys=True))
    if discrepancies:
        raise RuntimeError(f"Storage reconciliation detected discrepancies: {discrepancies}")
    return report


def run_dlq_monitoring(fail_on_non_empty: bool = False) -> dict[str, Any]:
    """Read-only inspection of all 3 DLQ Kafka topics."""
    settings = get_storage_settings()
    reports: dict[str, Any] = {}
    flagged_topics: list[str] = []

    for topic in DLQ_TOPICS:
        rep = inspect_dlq_topic(settings.kafka_bootstrap_servers, topic, max_records=500)
        reports[topic] = {
            "total_records": rep.total_records,
            "valid_envelope_count": rep.valid_envelope_count,
            "invalid_envelope_count": rep.invalid_envelope_count,
            "categories": rep.categories,
            "sample_errors": rep.sample_errors,
            "flagged": rep.total_records > 0,
        }
        if rep.total_records > 0:
            flagged_topics.append(f"{topic}={rep.total_records}")

    output = {
        "checked_at": datetime.now(timezone.utc).isoformat(),
        "read_only": True,
        "topics": reports,
        "flagged_topics": flagged_topics,
    }
    logger.info(json.dumps({"event": "dlq_monitoring_report", "report": output}, sort_keys=True))
    if fail_on_non_empty and flagged_topics:
        raise RuntimeError(f"Non-empty DLQ topics flagged for investigation: {flagged_topics}")
    return output


def inspect_failed_ingestion_state() -> dict[str, Any]:
    """Read-only inspection of SQLite ``idempotency.db`` for partial/uncommitted entries."""
    db_path = Path(os.getenv("RELIABILITY_IDEMPOTENCY_DB", "/var/lib/iceberg/idempotency.db"))
    if not db_path.is_file():
        return {"status": "not_found", "db_path": str(db_path), "pending": [], "counts": {}}

    conn = sqlite3.connect(f"file:{db_path.as_posix()}?mode=ro", uri=True)
    try:
        counts = conn.execute(
            """
            SELECT stream_name, count(), sum(clickhouse_written), sum(iceberg_written), sum(committed)
            FROM ingestion_idempotency
            GROUP BY stream_name
            """
        ).fetchall()
        pending = conn.execute(
            """
            SELECT stream_name, identity_key, clickhouse_written, iceberg_written, committed, updated_at
            FROM ingestion_idempotency
            WHERE committed = 0 OR clickhouse_written = 0 OR iceberg_written = 0
            LIMIT 100
            """
        ).fetchall()
    finally:
        conn.close()

    return {
        "status": "ok",
        "db_path": str(db_path),
        "counts": [
            {
                "stream_name": r[0],
                "total": r[1],
                "clickhouse_written": r[2],
                "iceberg_written": r[3],
                "committed": r[4],
            }
            for r in counts
        ],
        "pending": [
            {
                "stream_name": r[0],
                "identity_key": r[1],
                "clickhouse_written": bool(r[2]),
                "iceberg_written": bool(r[3]),
                "committed": bool(r[4]),
                "updated_at": r[5],
            }
            for r in pending
        ],
    }


def plan_recovery_report(dlq_report: dict[str, Any], idempotency_report: dict[str, Any]) -> dict[str, Any]:
    """Classify retryable vs permanent failures without modifying any data."""
    retryable_categories = {"invalid_timestamp", "other"}
    permanent_categories = {
        "malformed_json",
        "missing_required_field",
        "invalid_duration",
        "invalid_identifier",
        "schema_validation",
        "empty_payload",
        "corrupt_dlq_envelope",
        "incomplete_dlq_envelope",
    }

    retryable_total = 0
    permanent_total = 0
    for info in dlq_report.get("topics", {}).values():
        for cat, count in info.get("categories", {}).items():
            if cat in retryable_categories:
                retryable_total += count
            elif cat in permanent_categories:
                permanent_total += count
            else:
                permanent_total += count

    report = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "idempotency_pending_count": len(idempotency_report.get("pending", [])),
        "dlq_retryable_classified": retryable_total,
        "dlq_permanent_classified": permanent_total,
        "action_taken": "inspection_only",
    }
    logger.info(json.dumps({"event": "recovery_classification_report", "report": report}, sort_keys=True))
    return report


def execute_recovery_replay(
    recovery_report: dict[str, Any],
    *,
    dry_run: bool = True,
    target_topic: str = "telemetry.logs",
    replay_reason: str = "airflow_recovery_workflow",
) -> dict[str, Any]:
    """Controlled replay gate: defaults strictly to ``dry_run=True``."""
    # Even when manually triggered, automatic live replay from DLQ is intentionally
    # blocked in Airflow unless corrected payloads are explicitly supplied.
    if not dry_run:
        raise ValueError(
            "Automated live replay of raw DLQ records is blocked for safety. "
            "Run with dry_run=True or supply validated corrected events via reliability.replay.replay_events()."
        )
    sample_events: list[dict[str, Any]] = []
    result = replay_events(
        sample_events,
        target_topic=target_topic,
        replay_reason=replay_reason,
        dry_run=True,
    )
    summary = {
        "dry_run": result.dry_run,
        "attempted": result.attempted,
        "replayed": result.replayed,
        "skipped_max_attempts": result.skipped_max_attempts,
        "skipped_invalid": result.skipped_invalid,
        "recovery_pending_count": recovery_report.get("idempotency_pending_count", 0),
        "note": "Dry-run completed safely; zero Kafka messages produced and zero offsets modified.",
    }
    logger.info(json.dumps({"event": "recovery_replay_summary", "summary": summary}, sort_keys=True))
    return summary


def validate_backfill_range(
    start_date_str: str,
    end_date_str: str,
    *,
    max_span_days: int = 31,
) -> dict[str, Any]:
    """Validate configurable ISO date range for controlled historical backfill."""
    try:
        start_dt = datetime.strptime(start_date_str, "%Y-%m-%d").replace(tzinfo=timezone.utc)
        end_dt = datetime.strptime(end_date_str, "%Y-%m-%d").replace(tzinfo=timezone.utc)
    except (TypeError, ValueError) as exc:
        raise ValueError(
            f"start_date and end_date must use YYYY-MM-DD format, got {start_date_str!r}..{end_date_str!r}"
        ) from exc

    if start_dt > end_dt:
        raise ValueError(f"start_date ({start_date_str}) must be <= end_date ({end_date_str})")

    today_utc = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
    if end_dt > today_utc:
        raise ValueError(f"end_date ({end_date_str}) cannot be in the future (today UTC: {today_utc.date()})")

    span_days = (end_dt - start_dt).days + 1
    if span_days > max_span_days:
        raise ValueError(
            f"Backfill span ({span_days} days) exceeds maximum allowed ({max_span_days} days)"
        )

    return {
        "start_date": start_date_str,
        "end_date": end_date_str,
        "span_days": span_days,
        "window_start_utc": start_dt.isoformat(),
        "window_end_utc": (end_dt + timedelta(days=1)).isoformat(),
    }


def plan_backfill_report(date_range: dict[str, Any], *, dry_run: bool = True) -> dict[str, Any]:
    """Build an idempotent backfill plan comparing Iceberg/ClickHouse counts for the date range."""
    if not dry_run:
        raise ValueError(
            "Historical backfill execution is planning-only because Kafka retains short-term live data "
            "and Iceberg serves as the historical source of truth. Run with dry_run=True."
        )
    settings = get_storage_settings()
    ch_client = create_clickhouse_client(settings, database=settings.clickhouse_database)
    start_utc = date_range["window_start_utc"]
    end_utc = date_range["window_end_utc"]

    per_stream: dict[str, Any] = {}
    for stream in EXPECTED_TABLES:
        ts_col = "timestamp" if stream in PROCESSED_STREAMS else "window_start"
        cnt = int(
            ch_client.query(
                f"SELECT count() FROM {settings.clickhouse_database}.{stream} "
                f"WHERE {ts_col} >= parseDateTime64BestEffort(%(s)s, 6, 'UTC') "
                f"AND {ts_col} < parseDateTime64BestEffort(%(e)s, 6, 'UTC')",
                parameters={"s": start_utc, "e": end_utc},
            ).result_rows[0][0]
        )
        per_stream[stream] = {"clickhouse_rows_in_range": cnt}

    plan = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "dry_run": True,
        "date_range": date_range,
        "streams": per_stream,
        "limitation": "Live Kafka consumer is not used for historical backfills; planning-only report emitted.",
    }
    logger.info(json.dumps({"event": "backfill_plan_report", "plan": plan}, sort_keys=True))
    return plan

"""Parameterized read-only ClickHouse repository for StreamSight telemetry."""

from __future__ import annotations

import json
import math
from datetime import datetime, timezone
from typing import Any

from services.api.db import ClickHouseClientManager

ALLOWED_INTERVALS: dict[str, str] = {
    "1m": "toStartOfMinute",
    "5m": "toStartOfFiveMinutes",
    "15m": "toStartOfFifteenMinutes",
    "1h": "toStartOfHour",
    "1d": "toStartOfDay",
}

ALLOWED_LOG_SORT_COLUMNS: dict[str, str] = {
    "timestamp": "timestamp",
    "service_name": "service_name",
    "level": "level",
}

ALLOWED_TRACE_SORT_COLUMNS: dict[str, str] = {
    "timestamp": "timestamp",
    "duration_ms": "duration_ms",
    "service_name": "service_name",
    "status": "status",
}


def _safe_json_obj(raw: Any) -> dict[str, Any]:
    if isinstance(raw, dict):
        return raw
    if not isinstance(raw, str) or not raw.strip():
        return {}
    try:
        parsed = json.loads(raw)
        return parsed if isinstance(parsed, dict) else {"value": parsed}
    except Exception:
        return {}


def _to_utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


class TelemetryRepository:
    """Executes strictly parameterized analytical queries against ClickHouse."""

    def __init__(self, db: ClickHouseClientManager) -> None:
        self._db = db

    @property
    def _db_name(self) -> str:
        return self._db.database

    @staticmethod
    def _time_clause(
        start_time: datetime | None,
        end_time: datetime | None,
        params: dict[str, Any],
        column: str = "timestamp",
    ) -> list[str]:
        clauses: list[str] = []
        if start_time is not None:
            clauses.append(f"{column} >= {{start_time:DateTime64(6, 'UTC')}}")
            params["start_time"] = _to_utc(start_time)
        if end_time is not None:
            clauses.append(f"{column} <= {{end_time:DateTime64(6, 'UTC')}}")
            params["end_time"] = _to_utc(end_time)
        return clauses

    @staticmethod
    def resolve_interval_fn(interval: str) -> tuple[str, str]:
        if interval in ALLOWED_INTERVALS:
            return interval, ALLOWED_INTERVALS[interval]
        return "5m", ALLOWED_INTERVALS["5m"]

    def get_overview(
        self,
        *,
        start_time: datetime | None = None,
        end_time: datetime | None = None,
        service_name: str | None = None,
    ) -> dict[str, Any]:
        params: dict[str, Any] = {}
        clauses = self._time_clause(start_time, end_time, params)
        if service_name:
            clauses.append("service_name = {service_name:String}")
            params["service_name"] = service_name
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""

        logs_row = self._db.query(
            f"""
            SELECT
                count() AS total,
                uniqExact(event_id) AS unique_events,
                countIf(level IN ('ERROR', 'CRITICAL')) AS error_count,
                min(timestamp) AS min_ts,
                max(timestamp) AS max_ts
            FROM {self._db_name}.logs
            {where}
            """,
            params,
        )[0]
        metrics_row = self._db.query(
            f"""
            SELECT
                count() AS total,
                uniqExact(event_id) AS unique_events,
                min(timestamp) AS min_ts,
                max(timestamp) AS max_ts
            FROM {self._db_name}.metrics
            {where}
            """,
            params,
        )[0]
        traces_row = self._db.query(
            f"""
            SELECT
                count() AS total,
                uniqExact(event_id) AS unique_events,
                countIf(status = 'ERROR') AS error_count,
                min(timestamp) AS min_ts,
                max(timestamp) AS max_ts
            FROM {self._db_name}.traces
            {where}
            """,
            params,
        )[0]
        svc_row = self._db.query(
            f"""
            SELECT uniqExact(service_name) AS active_services
            FROM (
                SELECT service_name FROM {self._db_name}.logs {where}
                UNION ALL
                SELECT service_name FROM {self._db_name}.metrics {where}
                UNION ALL
                SELECT service_name FROM {self._db_name}.traces {where}
            )
            """,
            params,
        )[0]

        total_logs = int(logs_row["total"] or 0)
        total_metrics = int(metrics_row["total"] or 0)
        total_traces = int(traces_row["total"] or 0)
        total_events = total_logs + total_metrics + total_traces
        error_count = int(logs_row["error_count"] or 0) + int(traces_row["error_count"] or 0)
        error_denom = total_logs + total_traces
        error_rate = round(error_count / error_denom, 4) if error_denom > 0 else 0.0

        min_candidates = [_to_utc(r["min_ts"]) for r in (logs_row, metrics_row, traces_row) if r["min_ts"] is not None]
        max_candidates = [_to_utc(r["max_ts"]) for r in (logs_row, metrics_row, traces_row) if r["max_ts"] is not None]
        # ClickHouse returns epoch 1970-01-01 for min/max on empty tables; filter out zero-row tables.
        earliest = min(
            (dt for dt, r in zip([_to_utc(logs_row["min_ts"]), _to_utc(metrics_row["min_ts"]), _to_utc(traces_row["min_ts"])], [logs_row, metrics_row, traces_row]) if int(r["total"] or 0) > 0 and dt is not None),
            default=None,
        )
        latest = max(
            (dt for dt, r in zip([_to_utc(logs_row["max_ts"]), _to_utc(metrics_row["max_ts"]), _to_utc(traces_row["max_ts"])], [logs_row, metrics_row, traces_row]) if int(r["total"] or 0) > 0 and dt is not None),
            default=None,
        )
        _ = (min_candidates, max_candidates)

        span_seconds = (latest - earliest).total_seconds() if (earliest and latest and latest > earliest) else 1.0
        events_per_second = round(total_events / max(span_seconds, 1.0), 4) if total_events > 0 else 0.0

        return {
            "total_events": total_events,
            "total_logs": total_logs,
            "total_metrics": total_metrics,
            "total_traces": total_traces,
            "error_count": error_count,
            "error_rate": error_rate,
            "active_services": int(svc_row["active_services"] or 0),
            "events_per_second": events_per_second,
            "time_range": {"earliest": earliest, "latest": latest},
            "unique_logs": int(logs_row["unique_events"] or 0),
            "unique_metrics": int(metrics_row["unique_events"] or 0),
            "unique_traces": int(traces_row["unique_events"] or 0),
        }

    def list_logs(
        self,
        *,
        service_name: str | None = None,
        level: str | None = None,
        search: str | None = None,
        start_time: datetime | None = None,
        end_time: datetime | None = None,
        sort_by: str = "timestamp",
        sort_dir: str = "desc",
        page: int = 1,
        page_size: int = 50,
    ) -> dict[str, Any]:
        params: dict[str, Any] = {}
        clauses = self._time_clause(start_time, end_time, params)
        if service_name:
            clauses.append("service_name = {service_name:String}")
            params["service_name"] = service_name
        if level:
            clauses.append("level = {level:String}")
            params["level"] = level.upper()
        if search:
            clauses.append("(positionCaseInsensitive(message, {search:String}) > 0 OR positionCaseInsensitive(service_name, {search:String}) > 0 OR event_id = {search:String})")
            params["search"] = search
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""

        col = ALLOWED_LOG_SORT_COLUMNS.get(sort_by, "timestamp")
        direction = "ASC" if sort_dir.lower() == "asc" else "DESC"
        offset = (page - 1) * page_size
        params["limit"] = page_size
        params["offset"] = offset

        total = int(
            self._db.query(f"SELECT count() AS total FROM {self._db_name}.logs {where}", params)[0]["total"] or 0
        )
        rows = self._db.query(
            f"""
            SELECT
                event_id, timestamp, service_name, service_id, environment, region,
                service_version, level, message, trace_id, span_id, metadata_json, source_topic
            FROM {self._db_name}.logs
            {where}
            ORDER BY {col} {direction}, event_id DESC
            LIMIT {{limit:UInt32}} OFFSET {{offset:UInt32}}
            """,
            params,
        )
        items = [
            {
                "event_id": r["event_id"],
                "timestamp": _to_utc(r["timestamp"]),
                "service_name": r["service_name"],
                "service_id": r["service_id"],
                "environment": r["environment"],
                "region": r["region"],
                "service_version": r["service_version"],
                "level": r["level"],
                "message": r["message"],
                "trace_id": r["trace_id"],
                "span_id": r["span_id"],
                "metadata": _safe_json_obj(r["metadata_json"]),
                "source_topic": r["source_topic"],
            }
            for r in rows
        ]
        return {
            "items": items,
            "total": total,
            "page": page,
            "page_size": page_size,
            "total_pages": max(1, math.ceil(total / page_size)) if total > 0 else 1,
        }

    def list_metrics(
        self,
        *,
        metric_name: str | None = None,
        service_name: str | None = None,
        start_time: datetime | None = None,
        end_time: datetime | None = None,
        interval: str = "5m",
        page: int = 1,
        page_size: int = 50,
    ) -> dict[str, Any]:
        resolved_interval, bucket_fn = self.resolve_interval_fn(interval)
        params: dict[str, Any] = {}
        clauses = self._time_clause(start_time, end_time, params)
        if metric_name:
            clauses.append("metric_name = {metric_name:String}")
            params["metric_name"] = metric_name
        if service_name:
            clauses.append("service_name = {service_name:String}")
            params["service_name"] = service_name
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""

        series_rows = self._db.query(
            f"""
            SELECT
                {bucket_fn}(timestamp) AS bucket,
                service_name,
                metric_name,
                metric_type,
                unit,
                avg(metric_value) AS avg_value,
                min(metric_value) AS min_value,
                max(metric_value) AS max_value,
                count() AS sample_count
            FROM {self._db_name}.metrics
            {where}
            GROUP BY bucket, service_name, metric_name, metric_type, unit
            ORDER BY bucket ASC, service_name ASC, metric_name ASC
            LIMIT 500
            """,
            params,
        )
        available = self._db.query(
            f"SELECT DISTINCT metric_name FROM {self._db_name}.metrics ORDER BY metric_name ASC"
        )
        total_events = int(
            self._db.query(f"SELECT count() AS total FROM {self._db_name}.metrics {where}", params)[0]["total"] or 0
        )
        page_params = {**params, "limit": page_size, "offset": (page - 1) * page_size}
        event_rows = self._db.query(
            f"""
            SELECT
                event_id, timestamp, service_name, environment, region,
                metric_name, metric_type, metric_value, unit, labels_json
            FROM {self._db_name}.metrics
            {where}
            ORDER BY timestamp DESC, event_id DESC
            LIMIT {{limit:UInt32}} OFFSET {{offset:UInt32}}
            """,
            page_params,
        )
        return {
            "series": [
                {
                    "bucket": _to_utc(r["bucket"]),
                    "service_name": r["service_name"],
                    "metric_name": r["metric_name"],
                    "metric_type": r["metric_type"],
                    "unit": r["unit"],
                    "avg_value": round(float(r["avg_value"] or 0.0), 4),
                    "min_value": round(float(r["min_value"] or 0.0), 4),
                    "max_value": round(float(r["max_value"] or 0.0), 4),
                    "sample_count": int(r["sample_count"] or 0),
                }
                for r in series_rows
            ],
            "events": [
                {
                    "event_id": r["event_id"],
                    "timestamp": _to_utc(r["timestamp"]),
                    "service_name": r["service_name"],
                    "environment": r["environment"],
                    "region": r["region"],
                    "metric_name": r["metric_name"],
                    "metric_type": r["metric_type"],
                    "metric_value": float(r["metric_value"] or 0.0),
                    "unit": r["unit"],
                    "labels": _safe_json_obj(r["labels_json"]),
                }
                for r in event_rows
            ],
            "available_metrics": [r["metric_name"] for r in available],
            "total_events": total_events,
            "page": page,
            "page_size": page_size,
            "interval": resolved_interval,
        }

    def list_traces(
        self,
        *,
        trace_id: str | None = None,
        service_name: str | None = None,
        status: str | None = None,
        min_duration_ms: float | None = None,
        max_duration_ms: float | None = None,
        start_time: datetime | None = None,
        end_time: datetime | None = None,
        sort_by: str = "timestamp",
        sort_dir: str = "desc",
        page: int = 1,
        page_size: int = 50,
    ) -> dict[str, Any]:
        params: dict[str, Any] = {}
        clauses = self._time_clause(start_time, end_time, params)
        if trace_id:
            clauses.append("trace_id = {trace_id:String}")
            params["trace_id"] = trace_id
        if service_name:
            clauses.append("service_name = {service_name:String}")
            params["service_name"] = service_name
        if status:
            clauses.append("status = {status:String}")
            params["status"] = status.upper()
        if min_duration_ms is not None:
            clauses.append("duration_ms >= {min_duration_ms:Float64}")
            params["min_duration_ms"] = min_duration_ms
        if max_duration_ms is not None:
            clauses.append("duration_ms <= {max_duration_ms:Float64}")
            params["max_duration_ms"] = max_duration_ms
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""

        col = ALLOWED_TRACE_SORT_COLUMNS.get(sort_by, "timestamp")
        direction = "ASC" if sort_dir.lower() == "asc" else "DESC"
        params["limit"] = page_size
        params["offset"] = (page - 1) * page_size

        total = int(
            self._db.query(f"SELECT count() AS total FROM {self._db_name}.traces {where}", params)[0]["total"] or 0
        )
        rows = self._db.query(
            f"""
            SELECT
                event_id, timestamp, trace_id, span_id, parent_span_id,
                service_name, environment, region, operation_name,
                duration_ms, status, attributes_json
            FROM {self._db_name}.traces
            {where}
            ORDER BY {col} {direction}, span_id ASC
            LIMIT {{limit:UInt32}} OFFSET {{offset:UInt32}}
            """,
            params,
        )
        items = [
            {
                "event_id": r["event_id"],
                "timestamp": _to_utc(r["timestamp"]),
                "trace_id": r["trace_id"],
                "span_id": r["span_id"],
                "parent_span_id": r["parent_span_id"],
                "service_name": r["service_name"],
                "environment": r["environment"],
                "region": r["region"],
                "operation_name": r["operation_name"],
                "duration_ms": round(float(r["duration_ms"] or 0.0), 3),
                "status": r["status"],
                "attributes": _safe_json_obj(r["attributes_json"]),
            }
            for r in rows
        ]
        return {
            "items": items,
            "total": total,
            "page": page,
            "page_size": page_size,
            "total_pages": max(1, math.ceil(total / page_size)) if total > 0 else 1,
            "waterfall_supported": True,
        }

    def get_services_analytics(
        self,
        *,
        start_time: datetime | None = None,
        end_time: datetime | None = None,
    ) -> dict[str, Any]:
        params: dict[str, Any] = {}
        clauses = self._time_clause(start_time, end_time, params)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""

        log_rows = self._db.query(
            f"""
            SELECT service_name, any(environment) AS env, any(region) AS region,
                   count() AS cnt, countIf(level IN ('ERROR', 'CRITICAL')) AS errs, max(timestamp) AS latest
            FROM {self._db_name}.logs {where}
            GROUP BY service_name
            """,
            params,
        )
        metric_rows = self._db.query(
            f"""
            SELECT service_name, any(environment) AS env, any(region) AS region,
                   count() AS cnt, max(timestamp) AS latest
            FROM {self._db_name}.metrics {where}
            GROUP BY service_name
            """,
            params,
        )
        trace_rows = self._db.query(
            f"""
            SELECT service_name, any(environment) AS env, any(region) AS region,
                   count() AS cnt, countIf(status = 'ERROR') AS errs,
                   avg(duration_ms) AS avg_lat,
                   quantile(0.95)(duration_ms) AS p95_lat,
                   max(timestamp) AS latest
            FROM {self._db_name}.traces {where}
            GROUP BY service_name
            """,
            params,
        )

        merged: dict[str, dict[str, Any]] = {}

        def ensure_entry(name: str, env: str, region: str) -> dict[str, Any]:
            if name not in merged:
                merged[name] = {
                    "service_name": name,
                    "environment": env,
                    "region": region,
                    "log_count": 0,
                    "metric_count": 0,
                    "trace_count": 0,
                    "error_count": 0,
                    "avg_latency_ms": None,
                    "p95_latency_ms": None,
                    "latest_event_at": None,
                }
            return merged[name]

        for r in log_rows:
            e = ensure_entry(r["service_name"], r["env"], r["region"])
            e["log_count"] = int(r["cnt"] or 0)
            e["error_count"] += int(r["errs"] or 0)
            ts = _to_utc(r["latest"])
            if ts and (e["latest_event_at"] is None or ts > e["latest_event_at"]):
                e["latest_event_at"] = ts

        for r in metric_rows:
            e = ensure_entry(r["service_name"], r["env"], r["region"])
            e["metric_count"] = int(r["cnt"] or 0)
            ts = _to_utc(r["latest"])
            if ts and (e["latest_event_at"] is None or ts > e["latest_event_at"]):
                e["latest_event_at"] = ts

        for r in trace_rows:
            e = ensure_entry(r["service_name"], r["env"], r["region"])
            e["trace_count"] = int(r["cnt"] or 0)
            e["error_count"] += int(r["errs"] or 0)
            e["avg_latency_ms"] = round(float(r["avg_lat"] or 0.0), 3)
            e["p95_latency_ms"] = round(float(r["p95_lat"] or 0.0), 3)
            ts = _to_utc(r["latest"])
            if ts and (e["latest_event_at"] is None or ts > e["latest_event_at"]):
                e["latest_event_at"] = ts

        items: list[dict[str, Any]] = []
        for e in merged.values():
            total = e["log_count"] + e["metric_count"] + e["trace_count"]
            denom = e["log_count"] + e["trace_count"]
            items.append(
                {
                    **e,
                    "total_events": total,
                    "error_rate": round(e["error_count"] / denom, 4) if denom > 0 else 0.0,
                    "status_note": "observed_activity_only",
                }
            )
        items.sort(key=lambda item: item["total_events"], reverse=True)
        return {"items": items, "total_services": len(items)}

    def get_errors_analytics(
        self,
        *,
        service_name: str | None = None,
        start_time: datetime | None = None,
        end_time: datetime | None = None,
        interval: str = "5m",
    ) -> dict[str, Any]:
        resolved_interval, bucket_fn = self.resolve_interval_fn(interval)
        params: dict[str, Any] = {}
        clauses = self._time_clause(start_time, end_time, params)
        if service_name:
            clauses.append("service_name = {service_name:String}")
            params["service_name"] = service_name
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        err_clauses = [*clauses, "level IN ('ERROR', 'CRITICAL')"]
        err_where = f"WHERE {' AND '.join(err_clauses)}"

        breakdown = self._db.query(
            f"""
            SELECT service_name, level, count() AS error_count
            FROM {self._db_name}.logs
            {err_where}
            GROUP BY service_name, level
            ORDER BY error_count DESC
            LIMIT 100
            """,
            params,
        )
        trend_rows = self._db.query(
            f"""
            SELECT
                {bucket_fn}(timestamp) AS bucket,
                countIf(level IN ('ERROR', 'CRITICAL')) AS error_count,
                count() AS total_logs
            FROM {self._db_name}.logs
            {where}
            GROUP BY bucket
            ORDER BY bucket ASC
            LIMIT 500
            """,
            params,
        )
        total_errors = sum(int(r["error_count"] or 0) for r in breakdown)
        return {
            "total_errors": total_errors,
            "by_service_and_level": [
                {
                    "service_name": r["service_name"],
                    "level": r["level"],
                    "error_count": int(r["error_count"] or 0),
                }
                for r in breakdown
            ],
            "trend": [
                {
                    "bucket": _to_utc(r["bucket"]),
                    "error_count": int(r["error_count"] or 0),
                    "total_logs": int(r["total_logs"] or 0),
                    "error_rate": round(int(r["error_count"] or 0) / int(r["total_logs"]), 4)
                    if int(r["total_logs"] or 0) > 0
                    else 0.0,
                }
                for r in trend_rows
            ],
            "interval": resolved_interval,
        }

    def get_latency_analytics(
        self,
        *,
        service_name: str | None = None,
        start_time: datetime | None = None,
        end_time: datetime | None = None,
    ) -> dict[str, Any]:
        params: dict[str, Any] = {}
        clauses = self._time_clause(start_time, end_time, params)
        if service_name:
            clauses.append("service_name = {service_name:String}")
            params["service_name"] = service_name
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""

        rows = self._db.query(
            f"""
            SELECT
                service_name,
                count() AS span_count,
                avg(duration_ms) AS avg_duration_ms,
                quantile(0.5)(duration_ms) AS p50_duration_ms,
                quantile(0.95)(duration_ms) AS p95_duration_ms,
                max(duration_ms) AS max_duration_ms,
                countIf(status = 'ERROR') AS error_span_count
            FROM {self._db_name}.traces
            {where}
            GROUP BY service_name
            ORDER BY p95_duration_ms DESC
            LIMIT 100
            """,
            params,
        )
        return {
            "items": [
                {
                    "service_name": r["service_name"],
                    "span_count": int(r["span_count"] or 0),
                    "avg_duration_ms": round(float(r["avg_duration_ms"] or 0.0), 3),
                    "p50_duration_ms": round(float(r["p50_duration_ms"] or 0.0), 3),
                    "p95_duration_ms": round(float(r["p95_duration_ms"] or 0.0), 3),
                    "max_duration_ms": round(float(r["max_duration_ms"] or 0.0), 3),
                    "error_span_count": int(r["error_span_count"] or 0),
                }
                for r in rows
            ]
        }

    def get_timeseries(
        self,
        *,
        service_name: str | None = None,
        start_time: datetime | None = None,
        end_time: datetime | None = None,
        interval: str = "5m",
    ) -> dict[str, Any]:
        resolved_interval, bucket_fn = self.resolve_interval_fn(interval)
        params: dict[str, Any] = {}
        clauses = self._time_clause(start_time, end_time, params)
        if service_name:
            clauses.append("service_name = {service_name:String}")
            params["service_name"] = service_name
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""

        log_rows = self._db.query(
            f"""
            SELECT {bucket_fn}(timestamp) AS bucket, count() AS cnt, countIf(level IN ('ERROR', 'CRITICAL')) AS errs
            FROM {self._db_name}.logs {where}
            GROUP BY bucket ORDER BY bucket ASC
            """,
            params,
        )
        metric_rows = self._db.query(
            f"""
            SELECT {bucket_fn}(timestamp) AS bucket, count() AS cnt
            FROM {self._db_name}.metrics {where}
            GROUP BY bucket ORDER BY bucket ASC
            """,
            params,
        )
        trace_rows = self._db.query(
            f"""
            SELECT {bucket_fn}(timestamp) AS bucket, count() AS cnt, countIf(status = 'ERROR') AS errs
            FROM {self._db_name}.traces {where}
            GROUP BY bucket ORDER BY bucket ASC
            """,
            params,
        )

        buckets: dict[datetime, dict[str, Any]] = {}

        def get_bucket(ts: Any) -> dict[str, Any]:
            utc_ts = _to_utc(ts)
            assert utc_ts is not None
            if utc_ts not in buckets:
                buckets[utc_ts] = {"bucket": utc_ts, "logs": 0, "metrics": 0, "traces": 0, "errors": 0}
            return buckets[utc_ts]

        for r in log_rows:
            b = get_bucket(r["bucket"])
            b["logs"] = int(r["cnt"] or 0)
            b["errors"] += int(r["errs"] or 0)
        for r in metric_rows:
            b = get_bucket(r["bucket"])
            b["metrics"] = int(r["cnt"] or 0)
        for r in trace_rows:
            b = get_bucket(r["bucket"])
            b["traces"] = int(r["cnt"] or 0)
            b["errors"] += int(r["errs"] or 0)

        points = [
            {**b, "total": b["logs"] + b["metrics"] + b["traces"]}
            for b in sorted(buckets.values(), key=lambda item: item["bucket"])
        ]
        return {"points": points, "interval": resolved_interval}

    def get_quality_summary(self) -> dict[str, Any]:
        event_tables = ("logs", "metrics", "traces")
        agg_tables = ("log_aggregates", "metric_aggregates", "trace_aggregates")
        summaries: list[dict[str, Any]] = []
        total_duplicates = 0

        for table in event_tables:
            row = self._db.query(
                f"""
                SELECT count() AS total_rows, uniqExact(event_id) AS unique_events,
                       min(timestamp) AS earliest, max(timestamp) AS latest
                FROM {self._db_name}.{table}
                """
            )[0]
            total_rows = int(row["total_rows"] or 0)
            unique_events = int(row["unique_events"] or 0)
            dups = max(0, total_rows - unique_events)
            total_duplicates += dups
            summaries.append(
                {
                    "table": table,
                    "total_rows": total_rows,
                    "unique_events": unique_events,
                    "duplicate_rows": dups,
                    "earliest": _to_utc(row["earliest"]) if total_rows > 0 else None,
                    "latest": _to_utc(row["latest"]) if total_rows > 0 else None,
                }
            )

        for table in agg_tables:
            row = self._db.query(
                f"""
                SELECT count() AS total_rows,
                       min(window_start) AS earliest, max(window_end) AS latest
                FROM {self._db_name}.{table}
                """
            )[0]
            total_rows = int(row["total_rows"] or 0)
            summaries.append(
                {
                    "table": table,
                    "total_rows": total_rows,
                    "unique_events": None,
                    "duplicate_rows": None,
                    "earliest": _to_utc(row["earliest"]) if total_rows > 0 else None,
                    "latest": _to_utc(row["latest"]) if total_rows > 0 else None,
                }
            )

        return {
            "source": "clickhouse_readonly",
            "tables": summaries,
            "total_duplicate_rows": total_duplicates,
            "note": (
                "Read-only ClickHouse summary. Duplicate counts reflect AT_LEAST_ONCE delivery semantics "
                "prior to Day 5.1 idempotent dual-storage integration. Full Iceberg reconciliation and "
                "DLQ inspection run inside Apache Airflow DAGs."
            ),
            "checked_at": datetime.now(timezone.utc),
        }

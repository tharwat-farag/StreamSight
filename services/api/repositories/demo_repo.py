"""Read-only demo snapshot repository backed by compressed NDJSON files.

Preserves the exact API contracts of ``TelemetryRepository`` without requiring
ClickHouse, Docker, Kafka, or any live infrastructure connection.
"""

from __future__ import annotations

import gzip
import json
import math
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

REQUIRED_TABLES: tuple[str, ...] = (
    "logs",
    "metrics",
    "traces",
    "log_aggregates",
    "metric_aggregates",
    "trace_aggregates",
)

INTERVAL_SECONDS: dict[str, int] = {
    "1m": 60,
    "5m": 300,
    "15m": 900,
    "1h": 3600,
    "1d": 86400,
}


def _parse_ts(raw: Any) -> datetime | None:
    if raw is None:
        return None
    if isinstance(raw, datetime):
        return raw if raw.tzinfo is not None else raw.replace(tzinfo=timezone.utc)
    if not isinstance(raw, str):
        return None
    text = raw.strip()
    if not text:
        return None
    # ClickHouse JSONEachRow formats DateTime64 as "YYYY-MM-DD HH:MM:SS.ffffff" in UTC.
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    elif " " in text and "T" not in text:
        text = text.replace(" ", "T", 1)
    dt = datetime.fromisoformat(text)
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)


def _to_utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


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


def _bucket_dt(ts: datetime, interval: str) -> datetime:
    resolved = interval if interval in INTERVAL_SECONDS else "5m"
    secs = INTERVAL_SECONDS[resolved]
    utc_ts = ts.astimezone(timezone.utc)
    epoch = int(utc_ts.timestamp())
    return datetime.fromtimestamp(epoch - (epoch % secs), tz=timezone.utc)


def _quantile(values: list[float], q: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    if len(ordered) == 1:
        return ordered[0]
    pos = q * (len(ordered) - 1)
    lo = int(math.floor(pos))
    hi = int(math.ceil(pos))
    if lo == hi:
        return ordered[lo]
    frac = pos - lo
    return ordered[lo] + (ordered[hi] - ordered[lo]) * frac


def _in_range(ts: datetime | None, start_time: datetime | None, end_time: datetime | None) -> bool:
    if ts is None:
        return False
    if start_time is not None and ts < _to_utc(start_time):  # type: ignore[operator]
        return False
    if end_time is not None and ts > _to_utc(end_time):  # type: ignore[operator]
        return False
    return True


class DemoTelemetryRepository:
    """Thread-safe, immutable in-memory repository loaded from ``demo_data/*.json.gz``."""

    def __init__(self, data_dir: str | Path) -> None:
        self._data_dir = Path(data_dir)
        self._tables: dict[str, list[dict[str, Any]]] = {}
        self._manifest: dict[str, Any] = {}
        self._load_all()

    def _load_all(self) -> None:
        if not self._data_dir.is_dir():
            raise FileNotFoundError(f"Demo data directory not found: {self._data_dir}")

        manifest_path = self._data_dir / "manifest.json"
        if manifest_path.is_file():
            try:
                self._manifest = json.loads(manifest_path.read_text(encoding="utf-8-sig"))
            except Exception as exc:
                raise ValueError(f"Malformed demo manifest.json: {type(exc).__name__}") from exc

        for table in REQUIRED_TABLES:
            path = self._data_dir / f"{table}.json.gz"
            if not path.is_file():
                raise FileNotFoundError(f"Missing demo snapshot file: {path.name}")
            rows: list[dict[str, Any]] = []
            try:
                with gzip.open(path, "rt", encoding="utf-8") as fh:
                    for line_no, line in enumerate(fh, start=1):
                        text = line.strip()
                        if not text:
                            continue
                        obj = json.loads(text)
                        if not isinstance(obj, dict):
                            raise ValueError(f"Expected JSON object on line {line_no} of {path.name}")
                        rows.append(self._normalize_row(table, obj))
            except (OSError, json.JSONDecodeError, ValueError) as exc:
                raise ValueError(f"Failed to load demo snapshot {path.name}: {exc}") from exc
            self._tables[table] = rows

    @staticmethod
    def _normalize_row(table: str, row: dict[str, Any]) -> dict[str, Any]:
        out = dict(row)
        if table in {"logs", "metrics", "traces"}:
            out["timestamp"] = _parse_ts(out.get("timestamp"))
            out["processed_at"] = _parse_ts(out.get("processed_at"))
        else:
            out["window_start"] = _parse_ts(out.get("window_start"))
            out["window_end"] = _parse_ts(out.get("window_end"))
        if table == "metrics":
            out["metric_value"] = float(out.get("metric_value") or 0.0)
        elif table == "traces":
            out["duration_ms"] = float(out.get("duration_ms") or 0.0)
        return out

    @property
    def exported_at(self) -> str | None:
        return self._manifest.get("exported_at") if isinstance(self._manifest, dict) else None

    def ping(self) -> tuple[bool, str | None]:
        return (all(t in self._tables for t in REQUIRED_TABLES), None)

    def _filter_rows(
        self,
        table: str,
        *,
        service_name: str | None = None,
        start_time: datetime | None = None,
        end_time: datetime | None = None,
    ) -> list[dict[str, Any]]:
        rows = self._tables[table]
        out: list[dict[str, Any]] = []
        for r in rows:
            if service_name and r.get("service_name") != service_name:
                continue
            if not _in_range(r.get("timestamp"), start_time, end_time):
                continue
            out.append(r)
        return out

    def get_overview(
        self,
        *,
        start_time: datetime | None = None,
        end_time: datetime | None = None,
        service_name: str | None = None,
    ) -> dict[str, Any]:
        logs = self._filter_rows("logs", service_name=service_name, start_time=start_time, end_time=end_time)
        metrics = self._filter_rows("metrics", service_name=service_name, start_time=start_time, end_time=end_time)
        traces = self._filter_rows("traces", service_name=service_name, start_time=start_time, end_time=end_time)

        total_logs = len(logs)
        total_metrics = len(metrics)
        total_traces = len(traces)
        total_events = total_logs + total_metrics + total_traces
        error_count = sum(1 for r in logs if r.get("level") in {"ERROR", "CRITICAL"}) + sum(
            1 for r in traces if r.get("status") == "ERROR"
        )
        error_denom = total_logs + total_traces
        error_rate = round(error_count / error_denom, 4) if error_denom > 0 else 0.0

        active_services = len({r.get("service_name") for r in (*logs, *metrics, *traces) if r.get("service_name")})
        timestamps = [r["timestamp"] for r in (*logs, *metrics, *traces) if r.get("timestamp") is not None]
        earliest = min(timestamps) if timestamps else None
        latest = max(timestamps) if timestamps else None
        span_seconds = (latest - earliest).total_seconds() if (earliest and latest and latest > earliest) else 1.0
        events_per_second = round(total_events / max(span_seconds, 1.0), 4) if total_events > 0 else 0.0

        return {
            "total_events": total_events,
            "total_logs": total_logs,
            "total_metrics": total_metrics,
            "total_traces": total_traces,
            "error_count": error_count,
            "error_rate": error_rate,
            "active_services": active_services,
            "events_per_second": events_per_second,
            "time_range": {"earliest": earliest, "latest": latest},
            "unique_logs": len({r.get("event_id") for r in logs}),
            "unique_metrics": len({r.get("event_id") for r in metrics}),
            "unique_traces": len({r.get("event_id") for r in traces}),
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
        rows = self._filter_rows("logs", service_name=service_name, start_time=start_time, end_time=end_time)
        if level:
            lvl = level.upper()
            rows = [r for r in rows if str(r.get("level", "")).upper() == lvl]
        if search:
            needle = search.lower()
            rows = [
                r
                for r in rows
                if needle in str(r.get("message", "")).lower()
                or needle in str(r.get("service_name", "")).lower()
                or str(r.get("event_id", "")) == search
            ]

        reverse = sort_dir.lower() != "asc"
        key_name = sort_by if sort_by in {"timestamp", "service_name", "level"} else "timestamp"
        rows.sort(key=lambda r: str(r.get("event_id", "")), reverse=True)
        rows.sort(key=lambda r: (r.get(key_name) or ""), reverse=reverse)

        total = len(rows)
        start = (page - 1) * page_size
        sliced = rows[start : start + page_size]
        items = [
            {
                "event_id": r["event_id"],
                "timestamp": r["timestamp"],
                "service_name": r["service_name"],
                "service_id": r["service_id"],
                "environment": r["environment"],
                "region": r["region"],
                "service_version": r["service_version"],
                "level": r["level"],
                "message": r["message"],
                "trace_id": r.get("trace_id"),
                "span_id": r.get("span_id"),
                "metadata": _safe_json_obj(r.get("metadata_json")),
                "source_topic": r["source_topic"],
            }
            for r in sliced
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
        resolved_interval = interval if interval in INTERVAL_SECONDS else "5m"
        rows = self._filter_rows("metrics", service_name=service_name, start_time=start_time, end_time=end_time)
        if metric_name:
            rows = [r for r in rows if r.get("metric_name") == metric_name]

        grouped: dict[tuple[datetime, str, str, str, str], list[float]] = defaultdict(list)
        for r in rows:
            ts = r.get("timestamp")
            if ts is None:
                continue
            key = (
                _bucket_dt(ts, resolved_interval),
                str(r["service_name"]),
                str(r["metric_name"]),
                str(r["metric_type"]),
                str(r["unit"]),
            )
            grouped[key].append(float(r["metric_value"]))

        series = [
            {
                "bucket": bucket,
                "service_name": svc,
                "metric_name": mname,
                "metric_type": mtype,
                "unit": unit,
                "avg_value": round(sum(vals) / len(vals), 4),
                "min_value": round(min(vals), 4),
                "max_value": round(max(vals), 4),
                "sample_count": len(vals),
            }
            for (bucket, svc, mname, mtype, unit), vals in sorted(grouped.items(), key=lambda kv: (kv[0][0], kv[0][1], kv[0][2]))
        ][:500]

        available = sorted({str(r["metric_name"]) for r in self._tables["metrics"]})
        rows_sorted = sorted(rows, key=lambda r: (r["timestamp"], str(r["event_id"])), reverse=True)
        total_events = len(rows_sorted)
        start = (page - 1) * page_size
        events = [
            {
                "event_id": r["event_id"],
                "timestamp": r["timestamp"],
                "service_name": r["service_name"],
                "environment": r["environment"],
                "region": r["region"],
                "metric_name": r["metric_name"],
                "metric_type": r["metric_type"],
                "metric_value": float(r["metric_value"]),
                "unit": r["unit"],
                "labels": _safe_json_obj(r.get("labels_json")),
            }
            for r in rows_sorted[start : start + page_size]
        ]
        return {
            "series": series,
            "events": events,
            "available_metrics": available,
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
        rows = self._filter_rows("traces", service_name=service_name, start_time=start_time, end_time=end_time)
        if trace_id:
            rows = [r for r in rows if r.get("trace_id") == trace_id]
        if status:
            st = status.upper()
            rows = [r for r in rows if str(r.get("status", "")).upper() == st]
        if min_duration_ms is not None:
            rows = [r for r in rows if float(r.get("duration_ms", 0.0)) >= min_duration_ms]
        if max_duration_ms is not None:
            rows = [r for r in rows if float(r.get("duration_ms", 0.0)) <= max_duration_ms]

        reverse = sort_dir.lower() != "asc"
        key_name = sort_by if sort_by in {"timestamp", "duration_ms", "service_name", "status"} else "timestamp"
        rows.sort(key=lambda r: str(r.get("span_id", "")))
        rows.sort(key=lambda r: (r.get(key_name) if r.get(key_name) is not None else 0), reverse=reverse)

        total = len(rows)
        start = (page - 1) * page_size
        items = [
            {
                "event_id": r["event_id"],
                "timestamp": r["timestamp"],
                "trace_id": r["trace_id"],
                "span_id": r["span_id"],
                "parent_span_id": r.get("parent_span_id"),
                "service_name": r["service_name"],
                "environment": r["environment"],
                "region": r["region"],
                "operation_name": r["operation_name"],
                "duration_ms": round(float(r["duration_ms"]), 3),
                "status": r["status"],
                "attributes": _safe_json_obj(r.get("attributes_json")),
            }
            for r in rows[start : start + page_size]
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
        merged: dict[str, dict[str, Any]] = {}
        trace_durations: dict[str, list[float]] = defaultdict(list)

        def ensure(r: dict[str, Any]) -> dict[str, Any]:
            name = str(r["service_name"])
            if name not in merged:
                merged[name] = {
                    "service_name": name,
                    "environment": str(r.get("environment", "")),
                    "region": str(r.get("region", "")),
                    "log_count": 0,
                    "metric_count": 0,
                    "trace_count": 0,
                    "error_count": 0,
                    "avg_latency_ms": None,
                    "p95_latency_ms": None,
                    "latest_event_at": None,
                }
            return merged[name]

        for r in self._filter_rows("logs", start_time=start_time, end_time=end_time):
            e = ensure(r)
            e["log_count"] += 1
            if r.get("level") in {"ERROR", "CRITICAL"}:
                e["error_count"] += 1
            ts = r.get("timestamp")
            if ts and (e["latest_event_at"] is None or ts > e["latest_event_at"]):
                e["latest_event_at"] = ts

        for r in self._filter_rows("metrics", start_time=start_time, end_time=end_time):
            e = ensure(r)
            e["metric_count"] += 1
            ts = r.get("timestamp")
            if ts and (e["latest_event_at"] is None or ts > e["latest_event_at"]):
                e["latest_event_at"] = ts

        for r in self._filter_rows("traces", start_time=start_time, end_time=end_time):
            e = ensure(r)
            e["trace_count"] += 1
            if r.get("status") == "ERROR":
                e["error_count"] += 1
            trace_durations[e["service_name"]].append(float(r["duration_ms"]))
            ts = r.get("timestamp")
            if ts and (e["latest_event_at"] is None or ts > e["latest_event_at"]):
                e["latest_event_at"] = ts

        items: list[dict[str, Any]] = []
        for name, e in merged.items():
            durs = trace_durations.get(name, [])
            if durs:
                e["avg_latency_ms"] = round(sum(durs) / len(durs), 3)
                e["p95_latency_ms"] = round(_quantile(durs, 0.95), 3)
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
        resolved_interval = interval if interval in INTERVAL_SECONDS else "5m"
        logs = self._filter_rows("logs", service_name=service_name, start_time=start_time, end_time=end_time)

        breakdown_counts: dict[tuple[str, str], int] = defaultdict(int)
        trend_counts: dict[datetime, list[int]] = defaultdict(lambda: [0, 0])  # [errors, total]
        for r in logs:
            is_err = r.get("level") in {"ERROR", "CRITICAL"}
            if is_err:
                breakdown_counts[(str(r["service_name"]), str(r["level"]))] += 1
            ts = r.get("timestamp")
            if ts is not None:
                b = _bucket_dt(ts, resolved_interval)
                trend_counts[b][1] += 1
                if is_err:
                    trend_counts[b][0] += 1

        breakdown = [
            {"service_name": svc, "level": lvl, "error_count": cnt}
            for (svc, lvl), cnt in sorted(breakdown_counts.items(), key=lambda kv: kv[1], reverse=True)
        ][:100]
        trend = [
            {
                "bucket": b,
                "error_count": errs,
                "total_logs": total,
                "error_rate": round(errs / total, 4) if total > 0 else 0.0,
            }
            for b, (errs, total) in sorted(trend_counts.items(), key=lambda kv: kv[0])
        ][:500]
        return {
            "total_errors": sum(item["error_count"] for item in breakdown),
            "by_service_and_level": breakdown,
            "trend": trend,
            "interval": resolved_interval,
        }

    def get_latency_analytics(
        self,
        *,
        service_name: str | None = None,
        start_time: datetime | None = None,
        end_time: datetime | None = None,
    ) -> dict[str, Any]:
        traces = self._filter_rows("traces", service_name=service_name, start_time=start_time, end_time=end_time)
        grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for r in traces:
            grouped[str(r["service_name"])].append(r)

        items = []
        for svc, rows in grouped.items():
            durs = [float(r["duration_ms"]) for r in rows]
            items.append(
                {
                    "service_name": svc,
                    "span_count": len(rows),
                    "avg_duration_ms": round(sum(durs) / len(durs), 3),
                    "p50_duration_ms": round(_quantile(durs, 0.5), 3),
                    "p95_duration_ms": round(_quantile(durs, 0.95), 3),
                    "max_duration_ms": round(max(durs), 3),
                    "error_span_count": sum(1 for r in rows if r.get("status") == "ERROR"),
                }
            )
        items.sort(key=lambda i: i["p95_duration_ms"], reverse=True)
        return {"items": items[:100]}

    def get_timeseries(
        self,
        *,
        service_name: str | None = None,
        start_time: datetime | None = None,
        end_time: datetime | None = None,
        interval: str = "5m",
    ) -> dict[str, Any]:
        resolved_interval = interval if interval in INTERVAL_SECONDS else "5m"
        buckets: dict[datetime, dict[str, Any]] = {}

        def get_bucket(ts: datetime) -> dict[str, Any]:
            b = _bucket_dt(ts, resolved_interval)
            if b not in buckets:
                buckets[b] = {"bucket": b, "logs": 0, "metrics": 0, "traces": 0, "errors": 0}
            return buckets[b]

        for r in self._filter_rows("logs", service_name=service_name, start_time=start_time, end_time=end_time):
            if r.get("timestamp") is not None:
                entry = get_bucket(r["timestamp"])
                entry["logs"] += 1
                if r.get("level") in {"ERROR", "CRITICAL"}:
                    entry["errors"] += 1
        for r in self._filter_rows("metrics", service_name=service_name, start_time=start_time, end_time=end_time):
            if r.get("timestamp") is not None:
                get_bucket(r["timestamp"])["metrics"] += 1
        for r in self._filter_rows("traces", service_name=service_name, start_time=start_time, end_time=end_time):
            if r.get("timestamp") is not None:
                entry = get_bucket(r["timestamp"])
                entry["traces"] += 1
                if r.get("status") == "ERROR":
                    entry["errors"] += 1

        points = [
            {**b, "total": b["logs"] + b["metrics"] + b["traces"]}
            for b in sorted(buckets.values(), key=lambda item: item["bucket"])
        ]
        return {"points": points, "interval": resolved_interval}

    def get_quality_summary(self) -> dict[str, Any]:
        summaries: list[dict[str, Any]] = []
        total_duplicates = 0

        for table in ("logs", "metrics", "traces"):
            rows = self._tables[table]
            total_rows = len(rows)
            unique_events = len({r.get("event_id") for r in rows})
            dups = max(0, total_rows - unique_events)
            total_duplicates += dups
            timestamps = [r["timestamp"] for r in rows if r.get("timestamp") is not None]
            summaries.append(
                {
                    "table": table,
                    "total_rows": total_rows,
                    "unique_events": unique_events,
                    "duplicate_rows": dups,
                    "earliest": min(timestamps) if timestamps else None,
                    "latest": max(timestamps) if timestamps else None,
                }
            )

        for table in ("log_aggregates", "metric_aggregates", "trace_aggregates"):
            rows = self._tables[table]
            total_rows = len(rows)
            starts = [r["window_start"] for r in rows if r.get("window_start") is not None]
            ends = [r["window_end"] for r in rows if r.get("window_end") is not None]
            summaries.append(
                {
                    "table": table,
                    "total_rows": total_rows,
                    "unique_events": None,
                    "duplicate_rows": None,
                    "earliest": min(starts) if starts else None,
                    "latest": max(ends) if ends else None,
                }
            )

        exported_suffix = f" (exported {self.exported_at})" if self.exported_at else ""
        return {
            "source": "demo_snapshot_readonly",
            "tables": summaries,
            "total_duplicate_rows": total_duplicates,
            "note": (
                f"Read-only static demo snapshot{exported_suffix}. Not live streaming data. "
                "Duplicate counts reflect AT_LEAST_ONCE delivery semantics from the original local "
                "ClickHouse pipeline prior to Day 5.1 idempotent dual-storage integration."
            ),
            "checked_at": datetime.now(timezone.utc),
        }

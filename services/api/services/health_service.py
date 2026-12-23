"""Honest, read-only health checks for StreamSight platform components."""

from __future__ import annotations

import socket
import time
from datetime import datetime, timezone
from typing import Literal

import httpx

from services.api.config import ApiSettings
from services.api.db import ClickHouseClientManager


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _probe_http(component: str, url: str | None, *, expect_json_healthy: bool = False) -> dict[str, object]:
    checked_at = _now()
    if not url:
        return {
            "component": component,
            "status": "unknown",
            "detail": "Probe URL not configured in this environment",
            "latency_ms": None,
            "checked_at": checked_at,
        }
    started = time.perf_counter()
    try:
        with httpx.Client(timeout=3.0) as client:
            resp = client.get(url)
        latency_ms = round((time.perf_counter() - started) * 1000.0, 2)
        if resp.status_code != 200:
            return {
                "component": component,
                "status": "degraded" if resp.status_code < 500 else "unavailable",
                "detail": f"HTTP {resp.status_code}",
                "latency_ms": latency_ms,
                "checked_at": checked_at,
            }
        if expect_json_healthy:
            data = resp.json()
            if isinstance(data, dict):
                meta = data.get("metadatabase", {}).get("status")
                sched = data.get("scheduler", {}).get("status")
                if meta == "healthy" and sched == "healthy":
                    return {
                        "component": component,
                        "status": "healthy",
                        "detail": "metadatabase=healthy, scheduler=healthy",
                        "latency_ms": latency_ms,
                        "checked_at": checked_at,
                    }
                return {
                    "component": component,
                    "status": "degraded",
                    "detail": f"metadatabase={meta}, scheduler={sched}",
                    "latency_ms": latency_ms,
                    "checked_at": checked_at,
                }
        return {
            "component": component,
            "status": "healthy",
            "detail": "HTTP 200 OK",
            "latency_ms": latency_ms,
            "checked_at": checked_at,
        }
    except Exception as exc:
        latency_ms = round((time.perf_counter() - started) * 1000.0, 2)
        return {
            "component": component,
            "status": "unavailable",
            "detail": f"Unreachable ({type(exc).__name__})",
            "latency_ms": latency_ms,
            "checked_at": checked_at,
        }


def _probe_tcp(component: str, bootstrap: str | None) -> dict[str, object]:
    checked_at = _now()
    if not bootstrap:
        return {
            "component": component,
            "status": "unknown",
            "detail": "Bootstrap server not configured in this environment",
            "latency_ms": None,
            "checked_at": checked_at,
        }
    first = bootstrap.split(",")[0].strip()
    host, sep, port_str = first.rpartition(":")
    if not sep or not port_str.isdigit():
        return {
            "component": component,
            "status": "unknown",
            "detail": "Invalid bootstrap address format",
            "latency_ms": None,
            "checked_at": checked_at,
        }
    started = time.perf_counter()
    try:
        with socket.create_connection((host, int(port_str)), timeout=2.5):
            pass
        return {
            "component": component,
            "status": "healthy",
            "detail": "TCP reachable",
            "latency_ms": round((time.perf_counter() - started) * 1000.0, 2),
            "checked_at": checked_at,
        }
    except OSError as exc:
        return {
            "component": component,
            "status": "unavailable",
            "detail": f"TCP unreachable ({type(exc).__name__})",
            "latency_ms": round((time.perf_counter() - started) * 1000.0, 2),
            "checked_at": checked_at,
        }


def _probe_flink(settings: ApiSettings) -> dict[str, object]:
    url = f"{settings.flink_jobmanager_url}/jobs/overview" if settings.flink_jobmanager_url else None
    checked_at = _now()
    if not url:
        return {
            "component": "Apache Flink",
            "status": "unknown",
            "detail": "FLINK_JOBMANAGER_URL not configured in this environment",
            "latency_ms": None,
            "checked_at": checked_at,
        }
    started = time.perf_counter()
    try:
        with httpx.Client(timeout=3.0) as client:
            resp = client.get(url)
        latency_ms = round((time.perf_counter() - started) * 1000.0, 2)
        if resp.status_code != 200:
            return {
                "component": "Apache Flink",
                "status": "degraded",
                "detail": f"REST API HTTP {resp.status_code}",
                "latency_ms": latency_ms,
                "checked_at": checked_at,
            }
        jobs = resp.json().get("jobs", [])
        running = sum(1 for j in jobs if j.get("state") == "RUNNING")
        return {
            "component": "Apache Flink",
            "status": "healthy" if running > 0 else "degraded",
            "detail": f"{running} RUNNING job(s), {len(jobs)} total tracked",
            "latency_ms": latency_ms,
            "checked_at": checked_at,
        }
    except Exception as exc:
        return {
            "component": "Apache Flink",
            "status": "unavailable",
            "detail": f"Unreachable ({type(exc).__name__})",
            "latency_ms": round((time.perf_counter() - started) * 1000.0, 2),
            "checked_at": checked_at,
        }


def _probe_storage_ingestor(db: ClickHouseClientManager) -> dict[str, object]:
    checked_at = _now()
    started = time.perf_counter()
    try:
        rows = db.query(
            f"SELECT count() AS cnt, max(processed_at) AS latest FROM {db.database}.logs"
        )
        latency_ms = round((time.perf_counter() - started) * 1000.0, 2)
        cnt = int(rows[0]["cnt"] or 0)
        latest = rows[0]["latest"]
        if cnt == 0:
            return {
                "component": "Storage Ingestor",
                "status": "unknown",
                "detail": "No ingested log records observed yet; no dedicated ingestor health endpoint",
                "latency_ms": latency_ms,
                "checked_at": checked_at,
            }
        return {
            "component": "Storage Ingestor",
            "status": "unknown",
            "detail": f"No dedicated HTTP probe; latest stored processed_at={latest}",
            "latency_ms": latency_ms,
            "checked_at": checked_at,
        }
    except Exception as exc:
        return {
            "component": "Storage Ingestor",
            "status": "unknown",
            "detail": f"Cannot inspect ClickHouse freshness ({type(exc).__name__})",
            "latency_ms": round((time.perf_counter() - started) * 1000.0, 2),
            "checked_at": checked_at,
        }


def check_pipeline_health(settings: ApiSettings, db: ClickHouseClientManager | None) -> dict[str, object]:
    checked_at = _now()
    if settings.data_source_mode == "demo":
        names = (
            "Apache Kafka",
            "Schema Registry",
            "Apache Flink",
            "Storage Ingestor",
            "ClickHouse",
            "MinIO",
            "Apache Airflow",
        )
        components = [
            {
                "component": name,
                "status": "unknown",
                "detail": "Demo mode: serving static snapshot; live infrastructure not connected",
                "latency_ms": None,
                "checked_at": checked_at,
            }
            for name in names
        ]
        return {
            "overall_status": "unknown",
            "components": components,
            "checked_at": checked_at,
        }

    assert db is not None
    ch_start = time.perf_counter()
    ch_ok, ch_err = db.ping()
    ch_latency = round((time.perf_counter() - ch_start) * 1000.0, 2)

    components: list[dict[str, object]] = [
        _probe_tcp("Apache Kafka", settings.kafka_bootstrap_servers),
        _probe_http(
            "Schema Registry",
            f"{settings.schema_registry_url}/subjects" if settings.schema_registry_url else None,
        ),
        _probe_flink(settings),
        _probe_storage_ingestor(db),
        {
            "component": "ClickHouse",
            "status": "healthy" if ch_ok else "unavailable",
            "detail": "SELECT 1 OK (read-only)" if ch_ok else f"Unavailable ({ch_err})",
            "latency_ms": ch_latency,
            "checked_at": checked_at,
        },
        _probe_http("MinIO", settings.minio_health_url),
        _probe_http("Apache Airflow", settings.airflow_health_url, expect_json_healthy=True),
    ]

    statuses = {str(c["status"]) for c in components}
    overall: Literal["healthy", "degraded", "unknown"]
    if "unavailable" in statuses or "degraded" in statuses:
        overall = "degraded"
    elif "healthy" in statuses:
        overall = "healthy"
    else:
        overall = "unknown"

    return {
        "overall_status": overall,
        "components": components,
        "checked_at": checked_at,
    }

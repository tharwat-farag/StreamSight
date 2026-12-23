"""Unit tests for the Day 7 FastAPI data serving layer."""

from __future__ import annotations

import unittest
from datetime import datetime, timezone
from unittest.mock import MagicMock

from fastapi.testclient import TestClient

from services.api.config import ApiSettings, load_api_settings
from services.api.main import create_app


def _make_settings(**overrides: object) -> ApiSettings:
    defaults: dict[str, object] = {
        "api_env": "test",
        "api_host": "127.0.0.1",
        "api_port": 8000,
        "api_cors_origins": ("http://localhost:3000",),
        "api_rate_limit_per_minute": 1000,
        "api_query_timeout_seconds": 10,
        "api_log_level": "WARNING",
        "data_source_mode": "clickhouse",
        "demo_data_dir": "services/api/demo_data",
        "clickhouse_host": "localhost",
        "clickhouse_port": 8123,
        "clickhouse_database": "streamsight",
        "clickhouse_user": "readonly_user",
        "clickhouse_password": "secret",
        "clickhouse_secure": False,
        "kafka_bootstrap_servers": None,
        "schema_registry_url": None,
        "flink_jobmanager_url": None,
        "minio_health_url": None,
        "airflow_health_url": None,
        "storage_ingestor_status_mode": "clickhouse_freshness",
    }
    defaults.update(overrides)
    return ApiSettings(**defaults)  # type: ignore[arg-type]


class TestFastApiDay7Unit(unittest.TestCase):
    def setUp(self) -> None:
        self.db = MagicMock()
        self.db.database = "streamsight"
        self.db.ping.return_value = (True, None)
        self.db.query.return_value = [{"cnt": 0, "latest": None}]
        self.repo = MagicMock()
        self.app = create_app(settings=_make_settings(), db_manager=self.db, repo=self.repo)
        self.client = TestClient(self.app, raise_server_exceptions=False)

    def test_health_ok_and_degraded_without_leaking_secrets(self) -> None:
        resp = self.client.get("/health")
        self.assertEqual(resp.status_code, 200)
        body = resp.json()
        self.assertEqual(body["status"], "ok")
        self.assertEqual(body["clickhouse_status"], "healthy")
        self.assertNotIn("secret", resp.text)

        self.db.ping.return_value = (False, "ConnectionError")
        resp2 = self.client.get("/health")
        self.assertEqual(resp2.status_code, 200)
        self.assertEqual(resp2.json()["status"], "degraded")
        self.assertEqual(resp2.json()["clickhouse_status"], "unavailable")

    def test_overview_endpoint_returns_real_structure(self) -> None:
        now = datetime.now(timezone.utc)
        self.repo.get_overview.return_value = {
            "total_events": 346,
            "total_logs": 159,
            "total_metrics": 62,
            "total_traces": 125,
            "error_count": 21,
            "error_rate": 0.0739,
            "active_services": 18,
            "events_per_second": 0.05,
            "time_range": {"earliest": now, "latest": now},
            "unique_logs": 98,
            "unique_metrics": 52,
            "unique_traces": 88,
        }
        resp = self.client.get("/api/v1/analytics/overview?service=api-gateway")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()["total_events"], 346)
        self.repo.get_overview.assert_called_once()

    def test_logs_validation_rejects_invalid_level_and_bounds(self) -> None:
        self.assertEqual(self.client.get("/api/v1/logs?level=BOGUS").status_code, 422)
        self.assertEqual(self.client.get("/api/v1/logs?page=0").status_code, 422)
        self.assertEqual(self.client.get("/api/v1/logs?page_size=999").status_code, 422)
        self.assertEqual(self.client.get("/api/v1/logs?sort_by=DROP+TABLE").status_code, 422)

    def test_traces_and_metrics_validation(self) -> None:
        self.assertEqual(self.client.get("/api/v1/metrics?interval=99h").status_code, 422)
        self.assertEqual(self.client.get("/api/v1/traces?status=UNKNOWN").status_code, 422)
        self.assertEqual(self.client.get("/api/v1/traces?min_duration_ms=-5").status_code, 422)

    def test_pipeline_health_reports_unknown_when_unconfigured(self) -> None:
        resp = self.client.get("/api/v1/pipeline/health")
        self.assertEqual(resp.status_code, 200)
        statuses = {c["component"]: c["status"] for c in resp.json()["components"]}
        self.assertEqual(statuses["ClickHouse"], "healthy")
        self.assertEqual(statuses["Apache Kafka"], "unknown")
        self.assertEqual(statuses["Apache Flink"], "unknown")
        self.assertEqual(statuses["Apache Airflow"], "unknown")

    def test_database_error_returns_safe_503(self) -> None:
        self.repo.get_overview.side_effect = RuntimeError("internal db host=secret")
        resp = self.client.get("/api/v1/analytics/overview")
        self.assertEqual(resp.status_code, 503)
        self.assertNotIn("secret", resp.text)

    def test_config_rejects_bad_database_identifier(self) -> None:
        import os

        old = os.environ.get("CLICKHOUSE_DATABASE")
        try:
            os.environ["CLICKHOUSE_DATABASE"] = "streamsight; DROP TABLE logs"
            with self.assertRaises(ValueError):
                load_api_settings(use_dotenv=False)
        finally:
            if old is None:
                os.environ.pop("CLICKHOUSE_DATABASE", None)
            else:
                os.environ["CLICKHOUSE_DATABASE"] = old


if __name__ == "__main__":
    unittest.main()

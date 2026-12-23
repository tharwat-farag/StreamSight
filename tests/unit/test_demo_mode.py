"""Unit tests for DATA_SOURCE_MODE=demo static snapshot serving."""

from __future__ import annotations

import concurrent.futures
import gzip
import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from services.api.config import ApiSettings
from services.api.main import create_app
from services.api.repositories.demo_repo import DemoTelemetryRepository

DEMO_DIR = Path(__file__).resolve().parents[2] / "services" / "api" / "demo_data"


def _demo_settings(**overrides: object) -> ApiSettings:
    defaults: dict[str, object] = {
        "api_env": "production",
        "api_host": "127.0.0.1",
        "api_port": 8000,
        "api_cors_origins": ("https://stream-sight.vercel.app",),
        "api_rate_limit_per_minute": 1000,
        "api_query_timeout_seconds": 10,
        "api_log_level": "WARNING",
        "data_source_mode": "demo",
        "demo_data_dir": str(DEMO_DIR),
        "clickhouse_host": "",
        "clickhouse_port": 8123,
        "clickhouse_database": "streamsight",
        "clickhouse_user": "",
        "clickhouse_password": "",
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


class TestDemoModeAPI(unittest.TestCase):
    def setUp(self) -> None:
        self.app = create_app(settings=_demo_settings())
        self.client = TestClient(self.app, raise_server_exceptions=False)

    def test_all_endpoints_return_200_and_real_snapshot_counts(self) -> None:
        endpoints = [
            "/health",
            "/api/v1/analytics/overview",
            "/api/v1/analytics/services",
            "/api/v1/analytics/errors?interval=5m",
            "/api/v1/analytics/latency",
            "/api/v1/analytics/timeseries?interval=5m",
            "/api/v1/logs?page=1&page_size=10",
            "/api/v1/metrics?page=1&page_size=10&interval=5m",
            "/api/v1/traces?page=1&page_size=10",
            "/api/v1/pipeline/health",
            "/api/v1/quality/summary",
        ]
        for ep in endpoints:
            resp = self.client.get(ep, headers={"Origin": "https://stream-sight.vercel.app"})
            self.assertEqual(resp.status_code, 200, f"Failed on {ep}: {resp.text}")
            self.assertEqual(
                resp.headers.get("access-control-allow-origin"),
                "https://stream-sight.vercel.app",
            )

        ov = self.client.get("/api/v1/analytics/overview").json()
        self.assertEqual(ov["total_logs"], 159)
        self.assertEqual(ov["total_metrics"], 62)
        self.assertEqual(ov["total_traces"], 125)
        self.assertEqual(ov["total_events"], 346)

        h = self.client.get("/health").json()
        self.assertEqual(h["status"], "ok")
        self.assertEqual(h["clickhouse_status"], "unavailable")

        ph = self.client.get("/api/v1/pipeline/health").json()
        self.assertEqual(ph["overall_status"], "unknown")
        self.assertTrue(all(c["status"] == "unknown" for c in ph["components"]))

        qa = self.client.get("/api/v1/quality/summary").json()
        self.assertEqual(qa["source"], "demo_snapshot_readonly")
        self.assertEqual(len(qa["tables"]), 6)

    def test_filtering_sorting_pagination_and_empty_results(self) -> None:
        r_info = self.client.get("/api/v1/logs?level=INFO&page=1&page_size=5&sort_by=service_name&sort_dir=asc")
        self.assertEqual(r_info.status_code, 200)
        body = r_info.json()
        self.assertGreater(body["total"], 0)
        self.assertEqual(len(body["items"]), 5)
        self.assertTrue(all(item["level"] == "INFO" for item in body["items"]))

        r_empty = self.client.get("/api/v1/logs?service=does-not-exist")
        self.assertEqual(r_empty.status_code, 200)
        self.assertEqual(r_empty.json()["total"], 0)
        self.assertEqual(r_empty.json()["items"], [])

        r_trace = self.client.get("/api/v1/traces?status=OK&min_duration_ms=10")
        self.assertEqual(r_trace.status_code, 200)
        self.assertTrue(all(i["status"] == "OK" and i["duration_ms"] >= 10 for i in r_trace.json()["items"]))

        r_metric = self.client.get("/api/v1/metrics?interval=1h&page=1&page_size=5")
        self.assertEqual(r_metric.status_code, 200)
        self.assertEqual(r_metric.json()["interval"], "1h")

    def test_invalid_parameters_and_strict_cors(self) -> None:
        self.assertEqual(self.client.get("/api/v1/logs?level=BOGUS").status_code, 422)
        self.assertEqual(self.client.get("/api/v1/logs?page=0").status_code, 422)
        self.assertEqual(self.client.get("/api/v1/metrics?interval=99h").status_code, 422)
        self.assertEqual(self.client.get("/api/v1/traces?status=UNKNOWN").status_code, 422)

        evil = self.client.get("/api/v1/analytics/overview", headers={"Origin": "https://evil.example.com"})
        self.assertIsNone(evil.headers.get("access-control-allow-origin"))

    def test_missing_and_malformed_demo_files_raise(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(FileNotFoundError):
                DemoTelemetryRepository(Path(tmp))

            # Create malformed logs.json.gz
            with gzip.open(Path(tmp) / "logs.json.gz", "wt", encoding="utf-8") as fh:
                fh.write("{not valid json\n")
            with self.assertRaises(ValueError):
                DemoTelemetryRepository(Path(tmp))

    def test_concurrent_requests_in_demo_mode(self) -> None:
        urls = [
            "/health",
            "/api/v1/analytics/overview",
            "/api/v1/analytics/services",
            "/api/v1/logs?page=1&page_size=10",
            "/api/v1/metrics?page=1&page_size=10",
            "/api/v1/traces?page=1&page_size=10",
            "/api/v1/pipeline/health",
            "/api/v1/quality/summary",
        ] * 3  # 24 concurrent requests

        with concurrent.futures.ThreadPoolExecutor(max_workers=12) as ex:
            statuses = list(ex.map(lambda u: self.client.get(u).status_code, urls))
        self.assertEqual(statuses, [200] * len(urls))


if __name__ == "__main__":
    unittest.main()

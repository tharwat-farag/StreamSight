"""Integration tests for Day 5 DLQ inspection, replay, idempotent dual-write, and reconciliation."""

from __future__ import annotations

import json
import socket
import tempfile
import unittest
import uuid
from datetime import datetime, timezone
from pathlib import Path

import boto3

from reliability.dlq import DLQ_TOPICS, inspect_dlq_topic
from reliability.failure_simulator import IdempotentDualStorageCoordinator
from reliability.idempotency import IngestionIdempotencyStore
from reliability.reconciliation import reconcile_live_storage
from reliability.replay import replay_events
from storage.clickhouse.client import create_clickhouse_client
from storage.clickhouse.schema import ensure_clickhouse_schema
from storage.clickhouse.writer import ClickHouseWriter
from storage.config import load_storage_settings
from storage.iceberg.catalog import load_iceberg_catalog
from storage.iceberg.tables import ensure_iceberg_tables
from storage.iceberg.writer import IcebergWriter
from storage.ingestion.orchestrator import ensure_minio_bucket
from storage.schemas.mappings import map_stream_payload


def _tcp_open(host: str, port: int, timeout: float = 2.0) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


class _FailingIcebergFirstN:
    def __init__(self, real_writer: IcebergWriter, fail_count: int = 2) -> None:
        self._real = real_writer
        self._remaining = fail_count

    def write_batch(self, stream_name: str, rows: list[dict[str, object]]) -> int:
        if self._remaining > 0:
            self._remaining -= 1
            raise RuntimeError("Simulated Iceberg outage")
        return self._real.write_batch(stream_name, rows)


class TestReliabilityDay5Integration(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.settings = load_storage_settings(use_dotenv=False)
        k_host, _, k_port = cls.settings.kafka_bootstrap_servers.rpartition(":")
        if not _tcp_open(k_host, int(k_port)):
            raise unittest.SkipTest("Kafka not reachable")
        if not _tcp_open(cls.settings.clickhouse_host, cls.settings.clickhouse_port):
            raise unittest.SkipTest("ClickHouse not reachable")

    def test_dlq_inspection_read_only_all_topics(self) -> None:
        for topic in DLQ_TOPICS:
            report = inspect_dlq_topic(self.settings.kafka_bootstrap_servers, topic, max_records=100)
            self.assertEqual(report.topic, topic)
            self.assertGreaterEqual(report.total_records, 1)
            self.assertEqual(report.invalid_envelope_count, 0)

    def test_live_partial_failure_retry_and_reconciliation(self) -> None:
        ensure_minio_bucket(self.settings)
        ch = create_clickhouse_client(self.settings, database="default")
        ensure_clickhouse_schema(ch, self.settings.clickhouse_database)
        ch_writer = ClickHouseWriter(ch, self.settings.clickhouse_database, max_retries=1)

        catalog = load_iceberg_catalog(self.settings)
        test_ns = f"it_d5_{uuid.uuid4().hex[:8]}"
        test_warehouse = f"s3://{self.settings.minio_bucket}/_it/{test_ns}"
        ensure_iceberg_tables(catalog, test_ns, test_warehouse)
        real_ice = IcebergWriter(catalog, test_ns, max_retries=1)
        flaky_ice = _FailingIcebergFirstN(real_ice, fail_count=2)

        test_id = str(uuid.uuid4())
        now_iso = datetime.now(timezone.utc).isoformat()
        payload = {
            "event_id": test_id,
            "timestamp": now_iso,
            "service_name": "reliability-it-service",
            "level": "ERROR",
            "message": f"day5-it-{test_id}",
            "environment": "test",
            "trace_id": None,
            "span_id": None,
            "metadata": {"suite": "day5"},
            "processed_at": now_iso,
            "processing_stage": "enriched",
            "source_topic": "telemetry.logs",
            "service_metadata": {
                "service_id": "svc-it",
                "environment": "test",
                "region": "local",
                "service_version": "0.0.1",
            },
            "enrichment_status": "unknown_service",
        }
        row = map_stream_payload("logs", json.dumps(payload))

        try:
            with tempfile.TemporaryDirectory() as tmpdir:
                store = IngestionIdempotencyStore(Path(tmpdir) / "idem.db")
                coord = IdempotentDualStorageCoordinator(ch_writer, flaky_ice, store)

                # First attempt: ClickHouse OK, Iceberg FAIL -> uncommitted
                r1 = coord.write_and_commit("logs", [row])
                self.assertFalse(r1.both_succeeded)
                self.assertFalse(r1.offset_committed)

                # Second attempt: ClickHouse skipped (no duplicate!), Iceberg OK -> committed
                r2 = coord.write_and_commit("logs", [row])
                self.assertTrue(r2.both_succeeded)
                self.assertTrue(r2.offset_committed)
                self.assertEqual(r2.clickhouse_skipped, 1)
                store.close()

            rec = reconcile_live_storage(
                ch,
                catalog,
                database=self.settings.clickhouse_database,
                namespace=test_ns,
                stream_name="logs",
                expected_ids={test_id},
            )
            self.assertTrue(rec.is_complete)
            self.assertEqual(rec.clickhouse_unique, 1)
            self.assertEqual(rec.iceberg_unique, 1)
            self.assertEqual(rec.clickhouse_duplicates, 0)
            self.assertEqual(rec.iceberg_duplicates, 0)
        finally:
            ch.command(
                f"ALTER TABLE {self.settings.clickhouse_database}.logs DELETE WHERE event_id = '{test_id}'"
            )
            for table_name in list(catalog.list_tables(test_ns)):
                catalog.drop_table(table_name)
            catalog.drop_namespace(test_ns)
            s3 = boto3.client(
                "s3",
                endpoint_url=self.settings.minio_endpoint,
                aws_access_key_id=self.settings.minio_root_user,
                aws_secret_access_key=self.settings.minio_root_password,
                region_name=self.settings.minio_region,
            )
            prefix = f"_it/{test_ns}/"
            objs = s3.list_objects_v2(Bucket=self.settings.minio_bucket, Prefix=prefix).get("Contents", [])
            if objs:
                s3.delete_objects(
                    Bucket=self.settings.minio_bucket,
                    Delete={"Objects": [{"Key": o["Key"]} for o in objs]},
                )

    def test_replay_dry_run_mode(self) -> None:
        ev = {"event_id": str(uuid.uuid4()), "timestamp": datetime.now(timezone.utc).isoformat()}
        res = replay_events([ev], target_topic="telemetry.logs", replay_reason="audit_dry_run", dry_run=True)
        self.assertEqual(res.replayed, 1)
        self.assertTrue(res.dry_run)


if __name__ == "__main__":
    unittest.main()

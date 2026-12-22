"""Integration tests for ClickHouse, MinIO, Apache Iceberg, and restart persistence."""

from __future__ import annotations

import json
import os
import socket
import unittest
import uuid
from datetime import datetime, timezone

import boto3
import pyarrow as pa
import pyarrow.parquet as pq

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


class TestStorageDay4Integration(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.settings = load_storage_settings()
        ch_host = cls.settings.clickhouse_host
        ch_port = cls.settings.clickhouse_port
        if not _tcp_open(ch_host, ch_port):
            raise unittest.SkipTest(f"ClickHouse not reachable at {ch_host}:{ch_port}")
        endpoint = cls.settings.minio_endpoint.replace("http://", "").replace("https://", "")
        m_host, _, m_port = endpoint.rpartition(":")
        if not _tcp_open(m_host, int(m_port)):
            raise unittest.SkipTest(f"MinIO not reachable at {cls.settings.minio_endpoint}")

    def test_clickhouse_insert_and_read_round_trip(self) -> None:
        ch_client = create_clickhouse_client(self.settings, database="default")
        ensure_clickhouse_schema(ch_client, self.settings.clickhouse_database)
        writer = ClickHouseWriter(ch_client, self.settings.clickhouse_database)

        test_id = str(uuid.uuid4())
        now_iso = datetime.now(timezone.utc).isoformat()
        payload = {
            "event_id": test_id,
            "timestamp": now_iso,
            "service_name": "integration-test-service",
            "level": "INFO",
            "message": f"day4-ch-test-{test_id}",
            "environment": "test",
            "trace_id": None,
            "span_id": None,
            "metadata": {"test": True},
            "processed_at": now_iso,
            "processing_stage": "enriched",
            "source_topic": "telemetry.logs",
            "service_metadata": {
                "service_id": "svc-test",
                "environment": "test",
                "region": "local",
                "service_version": "0.0.1",
            },
            "enrichment_status": "unknown_service",
        }
        row = map_stream_payload("logs", json.dumps(payload))
        self.assertEqual(writer.write_batch("logs", [row]), 1)

        try:
            res = ch_client.query(
                f"SELECT event_id, service_name, message FROM {self.settings.clickhouse_database}.logs "
                f"WHERE event_id = %(eid)s",
                parameters={"eid": test_id},
            )
            self.assertEqual(len(res.result_rows), 1)
            self.assertEqual(res.result_rows[0][0], test_id)
            self.assertEqual(res.result_rows[0][1], "integration-test-service")
        finally:
            ch_client.command(
                f"ALTER TABLE {self.settings.clickhouse_database}.logs "
                f"DELETE WHERE event_id = '{test_id}'"
            )

    def test_minio_parquet_upload_list_download(self) -> None:
        ensure_minio_bucket(self.settings)
        s3 = boto3.client(
            "s3",
            endpoint_url=self.settings.minio_endpoint,
            aws_access_key_id=self.settings.minio_root_user,
            aws_secret_access_key=self.settings.minio_root_password,
            region_name=self.settings.minio_region,
        )
        key = f"_integration_tests/smoke-{uuid.uuid4().hex[:8]}.parquet"
        table = pa.table({"event_id": ["test-1"], "value": [42.5]})
        buf = pa.BufferOutputStream()
        pq.write_table(table, buf)
        raw_bytes = buf.getvalue().to_pybytes()

        s3.put_object(Bucket=self.settings.minio_bucket, Key=key, Body=raw_bytes)
        try:
            listed = s3.list_objects_v2(Bucket=self.settings.minio_bucket, Prefix=key)
            self.assertEqual(listed.get("KeyCount"), 1)
            fetched = s3.get_object(Bucket=self.settings.minio_bucket, Key=key)["Body"].read()
            restored = pq.read_table(pa.BufferReader(fetched))
            self.assertEqual(restored.to_pydict(), {"event_id": ["test-1"], "value": [42.5]})
        finally:
            s3.delete_object(Bucket=self.settings.minio_bucket, Key=key)

    def test_iceberg_table_append_snapshot_and_read_back(self) -> None:
        ensure_minio_bucket(self.settings)
        catalog = load_iceberg_catalog(self.settings)
        test_ns = f"it_{uuid.uuid4().hex[:8]}"
        test_warehouse = f"s3://{self.settings.minio_bucket}/_it/{test_ns}"
        ensure_iceberg_tables(catalog, test_ns, test_warehouse)
        writer = IcebergWriter(catalog, test_ns)

        test_id = str(uuid.uuid4())
        now_iso = datetime.now(timezone.utc).isoformat()
        payload = {
            "event_id": test_id,
            "timestamp": now_iso,
            "service_name": "integration-test-service",
            "metric_name": "cpu_usage_percent",
            "metric_type": "Gauge",
            "metric_value": 55.25,
            "unit": "percent",
            "environment": "test",
            "labels": {"suite": "day4"},
            "processed_at": now_iso,
            "processing_stage": "enriched",
            "source_topic": "telemetry.metrics",
            "service_metadata": {
                "service_id": "svc-test",
                "environment": "test",
                "region": "local",
                "service_version": "0.0.1",
            },
            "enrichment_status": "unknown_service",
        }
        row = map_stream_payload("metrics", json.dumps(payload))
        self.assertEqual(writer.write_batch("metrics", [row]), 1)

        table = catalog.load_table(f"{test_ns}.metrics")
        snapshots = list(table.snapshots())
        self.assertGreaterEqual(len(snapshots), 1)
        arrow_result = table.scan().to_arrow()
        self.assertEqual(arrow_result.num_rows, 1)
        self.assertEqual(arrow_result.column("event_id")[0].as_py(), test_id)
        self.assertAlmostEqual(arrow_result.column("metric_value")[0].as_py(), 55.25)

        # Clean up isolated test namespace tables and MinIO prefix.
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


if __name__ == "__main__":
    unittest.main()

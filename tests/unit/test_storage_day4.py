"""Unit tests for Day 4 storage config, mappings, writers, and dual-storage consistency."""

from __future__ import annotations

import json
import os
import tempfile
import unittest
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

from storage.clickhouse.writer import ClickHouseWriter
from storage.config import StorageConfigError, load_storage_settings
from storage.iceberg.tables import ICEBERG_SCHEMAS, rows_to_arrow_table
from storage.ingestion.orchestrator import SingleWriterLock, StorageIngestionOrchestrator
from storage.ingestion.processor import (
    DualStorageProcessor,
    DualStorageWriteError,
    deduplicate_batch_rows,
)
from storage.schemas.mappings import MappingError, map_stream_payload

_VALID_ENV: dict[str, str] = {
    "KAFKA_BOOTSTRAP_SERVERS": "localhost:29092",
    "CLICKHOUSE_USER": "streamsight",
    "CLICKHOUSE_PASSWORD": "test-ch-password",
    "MINIO_ROOT_USER": "streamsight",
    "MINIO_ROOT_PASSWORD": "test-minio-password",
}


class _FakeClickHouseClient:
    def __init__(self, fail_times: int = 0) -> None:
        self.fail_times = fail_times
        self.calls: list[tuple[str, list[list[object]]]] = []

    def insert(self, table: str, data: list[list[object]], column_names: list[str]) -> None:
        if self.fail_times > 0:
            self.fail_times -= 1
            raise RuntimeError("Transient ClickHouse error")
        self.calls.append((table, data))


class _FakeBatchWriter:
    def __init__(self, should_fail: bool = False) -> None:
        self.should_fail = should_fail
        self.batches: list[tuple[str, int]] = []

    def write_batch(self, stream_name: str, rows: list[dict[str, object]]) -> int:
        if self.should_fail:
            raise RuntimeError(f"Simulated failure on {stream_name}")
        self.batches.append((stream_name, len(rows)))
        return len(rows)


class _FakeMessage:
    def __init__(self, topic: str, value: bytes) -> None:
        self._topic = topic
        self._value = value

    def error(self) -> None:
        return None

    def topic(self) -> str:
        return self._topic

    def value(self) -> bytes:
        return self._value


class _FakeConsumer:
    def __init__(self, messages: list[_FakeMessage]) -> None:
        self._messages = list(messages)
        self.commits = 0
        self.closed = False

    def poll(self, timeout: float = 0.5) -> _FakeMessage | None:  # noqa: ARG002
        if self._messages:
            return self._messages.pop(0)
        return None

    def commit(self, asynchronous: bool = False) -> None:  # noqa: ARG002
        self.commits += 1

    def close(self) -> None:
        self.closed = True


class TestStorageDay4Unit(unittest.TestCase):
    def setUp(self) -> None:
        self.now_iso = datetime(2026, 12, 22, 22, 30, 0, tzinfo=timezone.utc).isoformat()
        self.log_payload = {
            "event_id": str(uuid.uuid4()),
            "timestamp": self.now_iso,
            "service_name": "api-gateway",
            "level": "INFO",
            "message": "ok",
            "environment": "production",
            "trace_id": None,
            "span_id": None,
            "metadata": {"status_code": 200},
            "processed_at": self.now_iso,
            "processing_stage": "enriched",
            "source_topic": "telemetry.logs",
            "service_metadata": {
                "service_id": "svc-001",
                "environment": "production",
                "region": "us-east-1",
                "service_version": "1.0.0",
            },
            "enrichment_status": "matched",
        }
        self.metric_agg_counter = {
            "window_start": self.now_iso,
            "window_end": self.now_iso,
            "service_name": "order-service",
            "metric_name": "request_count",
            "metric_type": "Counter",
            "unit": "requests",
            "observation_count": 3,
            "min_value": 100.0,
            "max_value": 140.0,
            "avg_value": None,
            "counter_delta": 40.0,
        }

    def test_config_requires_credentials_and_validates_bounds(self) -> None:
        with mock.patch.dict(os.environ, _VALID_ENV, clear=True):
            cfg = load_storage_settings(use_dotenv=False)
        self.assertEqual(cfg.clickhouse_database, "streamsight")
        self.assertEqual(cfg.minio_bucket, "streamsight-lakehouse")
        self.assertEqual(len(cfg.topic_to_stream), 6)

        for missing in ("CLICKHOUSE_PASSWORD", "MINIO_ROOT_PASSWORD"):
            env = {k: v for k, v in _VALID_ENV.items() if k != missing}
            with mock.patch.dict(os.environ, env, clear=True):
                with self.assertRaises(StorageConfigError):
                    load_storage_settings(use_dotenv=False)

        bad_reset = {**_VALID_ENV, "STORAGE_OFFSET_RESET": "beginning"}
        with mock.patch.dict(os.environ, bad_reset, clear=True):
            with self.assertRaises(StorageConfigError):
                load_storage_settings(use_dotenv=False)

    def test_mappings_preserve_utc_nulls_and_reject_invalid_payloads(self) -> None:
        row = map_stream_payload("logs", json.dumps(self.log_payload))
        self.assertEqual(row["event_id"], self.log_payload["event_id"])
        self.assertEqual(row["timestamp"].utcoffset(), timedelta(0))
        self.assertIsNone(row["trace_id"])
        self.assertEqual(row["service_id"], "svc-001")

        agg = map_stream_payload("metric_aggregates", json.dumps(self.metric_agg_counter))
        self.assertIsNone(agg["avg_value"])
        self.assertEqual(agg["counter_delta"], 40.0)

        with self.assertRaises(MappingError):
            map_stream_payload("logs", "{broken json")

        naive = dict(self.log_payload, timestamp="2026-12-22T22:30:00")
        with self.assertRaises(MappingError):
            map_stream_payload("logs", json.dumps(naive))

    def test_arrow_table_conversion_matches_iceberg_schema(self) -> None:
        try:
            import pyarrow  # noqa: F401
        except ImportError as exc:
            self.skipTest(f"pyarrow unavailable in this environment: {exc}")
        row = map_stream_payload("logs", json.dumps(self.log_payload))
        table = rows_to_arrow_table("logs", [row])
        self.assertEqual(table.num_rows, 1)
        self.assertEqual(len(table.schema), len(ICEBERG_SCHEMAS["logs"].fields))

        agg = map_stream_payload("metric_aggregates", json.dumps(self.metric_agg_counter))
        agg_table = rows_to_arrow_table("metric_aggregates", [agg])
        self.assertEqual(agg_table.num_rows, 1)
        self.assertIsNone(agg_table.column("avg_value")[0].as_py())

    def test_clickhouse_writer_retries_and_succeeds(self) -> None:
        fake_client = _FakeClickHouseClient(fail_times=2)
        writer = ClickHouseWriter(
            fake_client, "streamsight", max_retries=3, retry_backoff_seconds=0.001
        )
        row = map_stream_payload("logs", json.dumps(self.log_payload))
        written = writer.write_batch("logs", [row])
        self.assertEqual(written, 1)
        self.assertEqual(writer.retry_count, 2)
        self.assertEqual(writer.failed_write_count, 2)
        self.assertEqual(len(fake_client.calls), 1)

    def test_deduplicate_batch_rows_removes_duplicate_event_ids(self) -> None:
        row = map_stream_payload("logs", json.dumps(self.log_payload))
        deduped = deduplicate_batch_rows("logs", [row, row])
        self.assertEqual(len(deduped), 1)

    def test_partial_write_clickhouse_ok_iceberg_fail_does_not_commit_offsets(self) -> None:
        with mock.patch.dict(os.environ, _VALID_ENV, clear=True):
            settings = load_storage_settings(use_dotenv=False)

        ch_writer = _FakeBatchWriter(should_fail=False)
        ice_writer = _FakeBatchWriter(should_fail=True)
        processor = DualStorageProcessor(ch_writer, ice_writer)

        msg = _FakeMessage("processed.logs", json.dumps(self.log_payload).encode("utf-8"))
        consumer = _FakeConsumer([msg])
        orchestrator = StorageIngestionOrchestrator(
            settings, consumer=consumer, processor=processor
        )

        with self.assertRaises(DualStorageWriteError) as ctx:
            orchestrator.run(max_messages=1)

        self.assertTrue(ctx.exception.clickhouse_succeeded)
        self.assertFalse(ctx.exception.iceberg_succeeded)
        self.assertEqual(processor.partial_failure_count, 1)
        # Critical invariant: offsets MUST NOT be committed on partial write failure.
        self.assertEqual(consumer.commits, 0)
        self.assertTrue(consumer.closed)

    def test_single_writer_lock_blocks_concurrent_writer(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            lock_path = Path(tmpdir) / "catalog.writer.lock"
            with SingleWriterLock(lock_path):
                second = SingleWriterLock(lock_path)
                with self.assertRaises(RuntimeError):
                    second.acquire()


if __name__ == "__main__":
    unittest.main()

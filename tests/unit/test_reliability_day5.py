"""Unit tests for StreamSight Day 5 reliability, quality, retry, DLQ, replay, and reconciliation."""

from __future__ import annotations

import random
import sqlite3
import tempfile
import unittest
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

from reliability.config import ReliabilitySettings
from reliability.deduplication import Deduplicator, compute_event_identity
from reliability.dlq import categorize_error_reason
from reliability.failure_simulator import IdempotentDualStorageCoordinator
from reliability.idempotency import IngestionIdempotencyStore
from reliability.metrics import ReliabilityMetrics
from reliability.quality import validate_quality
from reliability.reconciliation import reconcile_id_lists
from reliability.replay import build_replay_payload, replay_events
from reliability.retry import RetryPolicy


class _SwitchableWriter:
    def __init__(self, fail: bool = False) -> None:
        self.fail = fail
        self.written: list[dict[str, object]] = []

    def write_batch(self, stream_name: str, rows: list[dict[str, object]]) -> int:  # noqa: ARG002
        if self.fail:
            raise RuntimeError("Simulated sink outage")
        self.written.extend(rows)
        return len(rows)


class _FakeProducer:
    def __init__(self) -> None:
        self.messages: list[tuple[str, bytes | None, bytes]] = []

    def produce(self, *, topic: str, key: bytes | None, value: bytes) -> None:
        self.messages.append((topic, key, value))

    def poll(self, timeout: float) -> int:  # noqa: ARG002
        return 0

    def flush(self, timeout: float) -> int:  # noqa: ARG002
        return 0


class TestReliabilityDay5Unit(unittest.TestCase):
    def setUp(self) -> None:
        self.now = datetime(2026, 12, 22, 23, 0, 0, tzinfo=timezone.utc)
        self.log = {
            "event_id": str(uuid.uuid4()),
            "timestamp": self.now.isoformat(),
            "service_name": "api-gateway",
            "level": "INFO",
            "message": "ok",
            "environment": "production",
            "trace_id": None,
            "span_id": None,
            "metadata": {},
        }
        self.metric = {
            "event_id": str(uuid.uuid4()),
            "timestamp": self.now.isoformat(),
            "service_name": "order-service",
            "metric_name": "cpu_usage_percent",
            "metric_type": "Gauge",
            "metric_value": 42.0,
            "unit": "percent",
            "environment": "production",
            "labels": {},
        }
        self.trace = {
            "event_id": str(uuid.uuid4()),
            "timestamp": self.now.isoformat(),
            "service_name": "payment-service",
            "trace_id": "0123456789abcdef0123456789abcdef",
            "span_id": "0123456789abcdef",
            "parent_span_id": None,
            "operation_name": "charge",
            "duration_ms": 25.0,
            "status": "OK",
            "attributes": {},
        }
        self.log_agg = {
            "window_start": self.now.isoformat(),
            "window_end": (self.now + timedelta(minutes=1)).isoformat(),
            "service_name": "api-gateway",
            "total_count": 5,
            "error_count": 1,
            "counts_by_level": {"INFO": 4, "ERROR": 1},
        }
        self.metric_agg_counter = {
            "window_start": self.now.isoformat(),
            "window_end": (self.now + timedelta(minutes=1)).isoformat(),
            "service_name": "order-service",
            "metric_name": "request_count",
            "metric_type": "Counter",
            "unit": "requests",
            "observation_count": 2,
            "min_value": 10.0,
            "max_value": 25.0,
            "avg_value": None,
            "counter_delta": 15.0,
        }
        self.trace_agg = {
            "window_start": self.now.isoformat(),
            "window_end": (self.now + timedelta(minutes=1)).isoformat(),
            "service_name": "payment-service",
            "unique_trace_count": 2,
            "span_count": 3,
            "root_span_count": 2,
            "error_span_count": 1,
            "avg_span_duration_ms": 40.0,
            "max_span_duration_ms": 80.0,
            "aggregation_scope": "service_window_span_and_trace_summary",
        }

    def test_settings_validation(self) -> None:
        self.assertEqual(ReliabilitySettings().max_retries, 4)
        with self.assertRaises(ValueError):
            ReliabilitySettings(max_retries=0)
        with self.assertRaises(ValueError):
            ReliabilitySettings(initial_backoff_seconds=5.0, max_backoff_seconds=1.0)

    def test_identity_and_deduplication_all_six_streams(self) -> None:
        self.assertEqual(compute_event_identity("logs", self.log), self.log["event_id"])
        self.assertEqual(
            compute_event_identity("log_aggregates", self.log_agg),
            compute_event_identity("log_aggregates", dict(self.log_agg)),
        )
        metrics = ReliabilityMetrics()
        dedup = Deduplicator(metrics=metrics)
        unique, dups = dedup.filter_unique("logs", [self.log, self.log])
        self.assertEqual(len(unique), 1)
        self.assertEqual(len(dups), 1)
        self.assertEqual(metrics.events_duplicate_total, 1)

    def test_data_quality_all_six_contracts(self) -> None:
        for stream, payload in (
            ("logs", self.log),
            ("metrics", self.metric),
            ("traces", self.trace),
            ("log_aggregates", self.log_agg),
            ("metric_aggregates", self.metric_agg_counter),
            ("trace_aggregates", self.trace_agg),
        ):
            with self.subTest(stream=stream):
                self.assertTrue(validate_quality(stream, payload).passed)

        # Invalid window ordering
        bad_window = dict(self.log_agg, window_end=self.log_agg["window_start"])
        res = validate_quality("log_aggregates", bad_window)
        self.assertFalse(res.passed)
        self.assertEqual(res.rule_name, "window_ordering")

        # Counter avg_value must be null
        bad_counter = dict(self.metric_agg_counter, avg_value=17.5)
        res_c = validate_quality("metric_aggregates", bad_counter)
        self.assertFalse(res_c.passed)
        self.assertEqual(res_c.rule_name, "counter_avg_nullable")

        # Invalid trace duration
        bad_trace = dict(self.trace, duration_ms=-2.0)
        self.assertFalse(validate_quality("traces", bad_trace).passed)

        # Naive timestamp
        bad_log = dict(self.log, timestamp="2026-12-22T23:00:00")
        self.assertFalse(validate_quality("logs", bad_log).passed)

    def test_retry_transient_vs_permanent_and_backoff_jitter(self) -> None:
        policy = RetryPolicy(max_attempts=3, initial_backoff_seconds=0.1, max_backoff_seconds=0.25, jitter_ratio=0.1)
        metrics = ReliabilityMetrics()
        delays: list[float] = []
        state = {"n": 0}

        def _flaky() -> str:
            state["n"] += 1
            if state["n"] < 3:
                raise sqlite3.OperationalError("database is locked")
            return "ok"

        out = policy.execute(
            "sqlite_op",
            _flaky,
            metrics=metrics,
            sleep_fn=delays.append,
            rng=random.Random(42),
        )
        self.assertEqual(out, "ok")
        self.assertEqual(metrics.retry_attempts_total, 2)
        self.assertEqual(len(delays), 2)
        self.assertLessEqual(delays[1], 0.25 * 1.1)

        # Permanent ValueError must NOT retry
        attempts = {"n": 0}

        def _perm() -> None:
            attempts["n"] += 1
            raise ValueError("bad schema")

        with self.assertRaises(ValueError):
            policy.execute("perm_op", _perm, metrics=metrics, sleep_fn=delays.append)
        self.assertEqual(attempts["n"], 1)

    def test_dlq_categorization(self) -> None:
        self.assertEqual(categorize_error_reason("Malformed JSON: bad char"), "malformed_json")
        self.assertEqual(categorize_error_reason("Missing required field(s): unit"), "missing_required_field")
        self.assertEqual(categorize_error_reason("Schema validation failed: duration_ms < 0"), "invalid_duration")
        self.assertEqual(categorize_error_reason("timestamp must be UTC"), "invalid_timestamp")

    def test_replay_preserves_identity_and_prevents_infinite_loops(self) -> None:
        producer = _FakeProducer()
        metrics = ReliabilityMetrics()
        already_maxed = build_replay_payload(self.log, attempt=3, replay_reason="prior")
        result = replay_events(
            [self.log, already_maxed, {"no_id": True}],
            target_topic="telemetry.logs",
            replay_reason="manual_fix",
            producer=producer,
            max_replay_attempts=3,
            metrics=metrics,
        )
        self.assertEqual(result.replayed, 1)
        self.assertEqual(result.skipped_max_attempts, 1)
        self.assertEqual(result.skipped_invalid, 1)
        self.assertEqual(len(producer.messages), 1)
        self.assertEqual(result.audit_records[0]["event_id"], self.log["event_id"])
        self.assertEqual(result.audit_records[0]["timestamp"], self.log["timestamp"])

    def test_dual_storage_scenarios_a_b_c_d(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            db = Path(tmpdir) / "idempotency.db"
            store = IngestionIdempotencyStore(db)
            metrics = ReliabilityMetrics()

            # Scenario A: CH succeeds, Iceberg fails -> retry skips CH, writes Iceberg, commits
            ch = _SwitchableWriter(fail=False)
            ice = _SwitchableWriter(fail=True)
            commits = {"n": 0}
            coord = IdempotentDualStorageCoordinator(ch, ice, store, metrics=metrics)

            r1 = coord.write_and_commit("logs", [self.log], commit_fn=lambda: commits.__setitem__("n", commits["n"] + 1))
            self.assertFalse(r1.both_succeeded)
            self.assertFalse(r1.offset_committed)
            self.assertEqual(commits["n"], 0)
            self.assertEqual(len(ch.written), 1)
            self.assertEqual(len(ice.written), 0)

            ice.fail = False
            r2 = coord.write_and_commit("logs", [self.log], commit_fn=lambda: commits.__setitem__("n", commits["n"] + 1))
            self.assertTrue(r2.both_succeeded)
            self.assertTrue(r2.offset_committed)
            self.assertEqual(r2.clickhouse_skipped, 1)
            self.assertEqual(len(ch.written), 1)  # NO duplicate written to ClickHouse!
            self.assertEqual(len(ice.written), 1)
            self.assertEqual(commits["n"], 1)

            # Scenario B: CH fails, Iceberg succeeds -> retry skips Iceberg, writes CH, commits
            ch.fail = True
            ice.fail = False
            r3 = coord.write_and_commit("metrics", [self.metric], commit_fn=lambda: commits.__setitem__("n", commits["n"] + 1))
            self.assertFalse(r3.both_succeeded)
            self.assertFalse(r3.offset_committed)
            ch.fail = False
            r4 = coord.write_and_commit("metrics", [self.metric], commit_fn=lambda: commits.__setitem__("n", commits["n"] + 1))
            self.assertTrue(r4.both_succeeded)
            self.assertEqual(r4.iceberg_skipped, 1)
            self.assertEqual(len(ice.written), 2)

            # Scenario C: Both fail -> no commit
            ch.fail = True
            ice.fail = True
            r5 = coord.write_and_commit("traces", [self.trace], commit_fn=lambda: commits.__setitem__("n", commits["n"] + 1))
            self.assertFalse(r5.both_succeeded)
            self.assertFalse(r5.offset_committed)

            # Scenario D: Restart recovery re-reads persisted SQLite idempotency ledger
            store.close()
            reopened = IngestionIdempotencyStore(db)
            ch.fail = False
            ice.fail = False
            coord2 = IdempotentDualStorageCoordinator(ch, ice, reopened, metrics=metrics)
            r6 = coord2.write_and_commit("logs", [self.log])
            self.assertTrue(r6.both_succeeded)
            self.assertEqual(r6.clickhouse_skipped, 1)
            self.assertEqual(r6.iceberg_skipped, 1)
            reopened.close()

            self.assertGreaterEqual(metrics.partial_storage_failures_total, 2)

    def test_reconciliation_detects_missing_and_duplicates(self) -> None:
        metrics = ReliabilityMetrics()
        res = reconcile_id_lists(
            "logs",
            expected_ids={"a", "b", "c"},
            clickhouse_ids=["a", "a", "b"],
            iceberg_ids=["a", "b", "c", "c"],
            metrics=metrics,
        )
        self.assertFalse(res.is_complete)
        self.assertEqual(res.missing_in_clickhouse, ("c",))
        self.assertEqual(res.missing_in_iceberg, ())
        self.assertEqual(res.clickhouse_duplicates, 1)
        self.assertEqual(res.iceberg_duplicates, 1)
        self.assertEqual(metrics.reconciliation_missing_events_total, 1)


if __name__ == "__main__":
    unittest.main()

"""Unit tests for Day 6 Airflow DAG helpers, validation rules, and safety gates."""

from __future__ import annotations

import ast
import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

DAGS_DIR = Path(__file__).resolve().parents[2] / "orchestration" / "airflow" / "dags"
if str(DAGS_DIR) not in sys.path:
    sys.path.insert(0, str(DAGS_DIR))

import streamsight_common as common  # noqa: E402


class TestAirflowDay6Unit(unittest.TestCase):
    def test_expected_dag_files_exist_and_parse(self) -> None:
        expected_files = (
            "streamsight_daily_data_quality.py",
            "streamsight_storage_reconciliation.py",
            "streamsight_dlq_monitoring.py",
            "streamsight_recovery_workflow.py",
            "streamsight_backfill_workflow.py",
        )
        dag_ids: list[str] = []
        for filename in expected_files:
            path = DAGS_DIR / filename
            self.assertTrue(path.is_file(), f"Missing DAG file: {filename}")
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=filename)
            for node in ast.walk(tree):
                if isinstance(node, ast.Call):
                    for kw in node.keywords:
                        if kw.arg == "dag_id" and isinstance(kw.value, ast.Constant):
                            dag_ids.append(str(kw.value.value))

        self.assertEqual(len(dag_ids), 5)
        self.assertEqual(len(set(dag_ids)), 5)

    def test_default_task_args_have_retries_and_timeout(self) -> None:
        self.assertGreaterEqual(common.DEFAULT_TASK_ARGS["retries"], 1)
        self.assertTrue(common.DEFAULT_TASK_ARGS["retry_exponential_backoff"])
        self.assertIsNotNone(common.DEFAULT_TASK_ARGS["execution_timeout"])
        self.assertIsNotNone(common.DEFAULT_TASK_ARGS["max_retry_delay"])

    def test_verify_expected_tables_pass_and_fail(self) -> None:
        ch_ok = {"tables": list(common.EXPECTED_TABLES)}
        ice_ok = {"tables": [f"streamsight.{t}" for t in common.EXPECTED_TABLES]}
        res = common.verify_expected_tables(ch_ok, ice_ok)
        self.assertEqual(res["status"], "ok")

        ch_missing = {"tables": ["logs", "metrics"]}
        with self.assertRaises(RuntimeError) as ctx:
            common.verify_expected_tables(ch_missing, ice_ok)
        self.assertIn("traces", str(ctx.exception))

    def test_validate_backfill_range_valid_and_invalid(self) -> None:
        yesterday = (datetime.now(timezone.utc) - timedelta(days=1)).strftime("%Y-%m-%d")
        res = common.validate_backfill_range(yesterday, yesterday)
        self.assertEqual(res["span_days"], 1)

        with self.assertRaises(ValueError):
            common.validate_backfill_range("2026-12-10", "2026-12-01")

        tomorrow = (datetime.now(timezone.utc) + timedelta(days=1)).strftime("%Y-%m-%d")
        with self.assertRaises(ValueError):
            common.validate_backfill_range(tomorrow, tomorrow)

        with self.assertRaises(ValueError):
            common.validate_backfill_range("bad-date", yesterday)

        with self.assertRaises(ValueError):
            common.validate_backfill_range("2026-01-01", "2026-03-01", max_span_days=31)

    def test_recovery_classification_and_dry_run_gate(self) -> None:
        dlq_report = {
            "topics": {
                "telemetry.logs.dlq": {
                    "categories": {"malformed_json": 3, "invalid_timestamp": 1}
                },
                "telemetry.metrics.dlq": {
                    "categories": {"missing_required_field": 2}
                },
            }
        }
        idem_report = {"pending": [{"identity_key": "abc"}]}
        plan = common.plan_recovery_report(dlq_report, idem_report)
        self.assertEqual(plan["dlq_retryable_classified"], 1)
        self.assertEqual(plan["dlq_permanent_classified"], 5)
        self.assertEqual(plan["idempotency_pending_count"], 1)
        self.assertEqual(plan["action_taken"], "inspection_only")

        summary = common.execute_recovery_replay(plan, dry_run=True)
        self.assertTrue(summary["dry_run"])
        self.assertEqual(summary["replayed"], 0)

        # Automated live replay from raw DLQ must be blocked.
        with self.assertRaises(ValueError):
            common.execute_recovery_replay(plan, dry_run=False)

    def test_row_to_quality_payload_preserves_counter_null_avg(self) -> None:
        now = datetime(2026, 12, 22, 12, 0, 0, tzinfo=timezone.utc)
        row = {
            "window_start": now,
            "window_end": now + timedelta(minutes=1),
            "service_name": "order-service",
            "metric_name": "request_count",
            "metric_type": "Counter",
            "unit": "requests",
            "observation_count": 2,
            "min_value": 10.0,
            "max_value": 20.0,
            "avg_value": None,
            "counter_delta": 10.0,
        }
        payload = common._row_to_quality_payload("metric_aggregates", row)
        self.assertIsNone(payload["avg_value"])
        self.assertEqual(payload["counter_delta"], 10.0)


if __name__ == "__main__":
    unittest.main()

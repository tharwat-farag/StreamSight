"""Unit tests for pure-Python StreamSight Flink pipeline components."""

from __future__ import annotations

import json
import unittest
import uuid
from datetime import datetime, timezone

from streaming.jobs.flink.aggregations import (
    aggregate_logs,
    aggregate_metrics,
    aggregate_traces,
)
from streaming.jobs.flink.config import FlinkConfigError, FlinkJobConfig
from streaming.jobs.flink.enrichments import build_service_metadata_map, enrich_event
from streaming.jobs.flink.transformations import (
    transform_log,
    transform_metric,
    transform_trace,
)
from streaming.jobs.flink.validators import (
    build_dlq_record,
    validate_log_json,
    validate_metric_json,
    validate_trace_json,
)


class TestFlinkPipelineComponents(unittest.TestCase):
    def setUp(self) -> None:
        self.ts = datetime(2026, 12, 22, 22, 0, 15, tzinfo=timezone.utc)
        self.processed_at = datetime(2026, 12, 22, 22, 0, 16, tzinfo=timezone.utc)
        self.metadata_map = build_service_metadata_map(service_count=50)
        self.valid_log = {
            "event_id": str(uuid.uuid4()),
            "timestamp": self.ts.isoformat(),
            "service_name": "api-gateway",
            "level": "ERROR",
            "message": "  Upstream timeout  ",
            "environment": "production",
            "trace_id": "0123456789abcdef0123456789abcdef",
            "span_id": "0123456789abcdef",
            "metadata": {"status_code": 504},
        }
        self.valid_metric = {
            "event_id": str(uuid.uuid4()),
            "timestamp": self.ts.isoformat(),
            "service_name": "order-service",
            "metric_name": "cpu_usage_percent",
            "metric_type": "Gauge",
            "metric_value": 64.5,
            "unit": "PERCENT",
            "environment": "staging",
            "labels": {"region": "us-east-1"},
        }
        self.valid_trace = {
            "event_id": str(uuid.uuid4()),
            "timestamp": self.ts.isoformat(),
            "service_name": "payment-service",
            "trace_id": "abcdef0123456789abcdef0123456789",
            "span_id": "fedcba9876543210",
            "parent_span_id": "0123456789abcdef",
            "operation_name": "charge_customer",
            "duration_ms": 42.345,
            "status": "OK",
            "attributes": {"http.status_code": 200},
        }

    def test_config_validation(self) -> None:
        cfg = FlinkJobConfig()
        self.assertEqual(cfg.kafka_bootstrap_servers, "kafka:9092")
        self.assertEqual(cfg.window_size_seconds, 60)

        with self.assertRaises(FlinkConfigError):
            FlinkJobConfig(offset_init="invalid")
        with self.assertRaises(FlinkConfigError):
            FlinkJobConfig(checkpoint_interval_ms=0)
        with self.assertRaises(FlinkConfigError):
            FlinkJobConfig(processed_logs_topic="telemetry.logs")

    def test_validators_accept_valid_events(self) -> None:
        self.assertTrue(validate_log_json(json.dumps(self.valid_log)).is_valid)
        self.assertTrue(validate_metric_json(json.dumps(self.valid_metric)).is_valid)
        self.assertTrue(validate_trace_json(json.dumps(self.valid_trace)).is_valid)

    def test_validators_reject_malformed_and_invalid_events(self) -> None:
        malformed = validate_log_json("{not valid json", "telemetry.logs")
        self.assertFalse(malformed.is_valid)
        self.assertIn("Malformed JSON", malformed.error_reason or "")

        missing_field = dict(self.valid_metric)
        del missing_field["metric_value"]
        res_metric = validate_metric_json(json.dumps(missing_field), "telemetry.metrics")
        self.assertFalse(res_metric.is_valid)
        self.assertIn("Missing required field", res_metric.error_reason or "")

        bad_trace = dict(self.valid_trace, duration_ms=-10.0)
        res_trace = validate_trace_json(json.dumps(bad_trace), "telemetry.traces")
        self.assertFalse(res_trace.is_valid)
        self.assertIn("Schema validation failed", res_trace.error_reason or "")

        dlq = build_dlq_record(res_trace, failed_at=self.processed_at)
        self.assertEqual(dlq["source_topic"], "telemetry.traces")
        self.assertEqual(dlq["event_id"], self.valid_trace["event_id"])
        self.assertEqual(dlq["event_type"], "trace")
        self.assertIn("error_reason", dlq)
        json.dumps(dlq)

    def test_validators_reject_naive_timestamp(self) -> None:
        bad_log = dict(self.valid_log, timestamp="2026-12-22T22:00:15")
        result = validate_log_json(json.dumps(bad_log), "telemetry.logs")
        self.assertFalse(result.is_valid)
        self.assertIn("timezone-aware", result.error_reason or "")

    def test_transformations_preserve_event_id_and_event_time(self) -> None:
        t_log = transform_log(self.valid_log, "telemetry.logs", processed_at=self.processed_at)
        self.assertEqual(t_log["event_id"], self.valid_log["event_id"])
        self.assertEqual(t_log["timestamp"], self.ts.isoformat())
        self.assertEqual(t_log["message"], "Upstream timeout")
        self.assertEqual(t_log["processing_stage"], "transformed")
        self.assertEqual(t_log["source_topic"], "telemetry.logs")

        t_metric = transform_metric(
            self.valid_metric, "telemetry.metrics", processed_at=self.processed_at
        )
        self.assertEqual(t_metric["unit"], "percent")
        self.assertEqual(t_metric["metric_value"], 64.5)

        t_trace = transform_trace(
            self.valid_trace, "telemetry.traces", processed_at=self.processed_at
        )
        self.assertEqual(t_trace["duration_ms"], 42.34)
        self.assertEqual(t_trace["parent_span_id"], self.valid_trace["parent_span_id"])

    def test_enrichment_known_and_unknown_services(self) -> None:
        t_log = transform_log(self.valid_log, "telemetry.logs", processed_at=self.processed_at)
        known = enrich_event(t_log, self.metadata_map)
        self.assertEqual(known["enrichment_status"], "matched")
        self.assertEqual(known["processing_stage"], "enriched")
        self.assertEqual(known["service_metadata"]["service_id"], "svc-001")

        unknown_input = dict(t_log, service_name="mystery-service")
        unknown = enrich_event(unknown_input, self.metadata_map)
        self.assertEqual(unknown["enrichment_status"], "unknown_service")
        self.assertEqual(unknown["service_metadata"]["region"], "unknown")

    def test_aggregations_logs_metrics_and_traces(self) -> None:
        start_ms = 1_766_440_800_000
        end_ms = start_ms + 60_000

        log_agg = aggregate_logs(
            start_ms,
            end_ms,
            "api-gateway",
            [
                {"level": "INFO"},
                {"level": "ERROR"},
                {"level": "CRITICAL"},
                {"level": "INFO"},
            ],
        )
        self.assertEqual(log_agg["total_count"], 4)
        self.assertEqual(log_agg["error_count"], 2)
        self.assertEqual(log_agg["counts_by_level"], {"CRITICAL": 1, "ERROR": 1, "INFO": 2})

        gauge_agg = aggregate_metrics(
            start_ms,
            end_ms,
            "order-service",
            "cpu_usage_percent",
            "Gauge",
            "percent",
            [{"metric_value": 20.0}, {"metric_value": 40.0}],
        )
        self.assertEqual(gauge_agg["avg_value"], 30.0)
        self.assertIsNone(gauge_agg["counter_delta"])

        counter_agg = aggregate_metrics(
            start_ms,
            end_ms,
            "order-service",
            "request_count",
            "Counter",
            "requests",
            [{"metric_value": 100}, {"metric_value": 135}],
        )
        self.assertIsNone(counter_agg["avg_value"])
        self.assertEqual(counter_agg["counter_delta"], 35.0)

        trace_agg = aggregate_traces(
            start_ms,
            end_ms,
            "api-gateway",
            [
                {
                    "trace_id": "t1",
                    "parent_span_id": None,
                    "duration_ms": 120.0,
                    "status": "OK",
                },
                {
                    "trace_id": "t1",
                    "parent_span_id": "s1",
                    "duration_ms": 40.0,
                    "status": "ERROR",
                },
                {
                    "trace_id": "t2",
                    "parent_span_id": None,
                    "duration_ms": 80.0,
                    "status": "OK",
                },
            ],
        )
        self.assertEqual(trace_agg["unique_trace_count"], 2)
        self.assertEqual(trace_agg["span_count"], 3)
        self.assertEqual(trace_agg["root_span_count"], 2)
        self.assertEqual(trace_agg["error_span_count"], 1)
        self.assertEqual(trace_agg["avg_span_duration_ms"], 80.0)
        self.assertEqual(trace_agg["max_span_duration_ms"], 120.0)


if __name__ == "__main__":
    unittest.main()

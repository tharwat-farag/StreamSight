"""Unit tests for streaming.schemas telemetry event models."""

from __future__ import annotations

import json
import math
import unittest
import uuid
from datetime import datetime, timedelta, timezone

from streaming.schemas import LogEvent, MetricEvent, TraceEvent


class TestTelemetrySchemas(unittest.TestCase):
    def setUp(self) -> None:
        self.now_utc = datetime.now(timezone.utc)
        self.event_id = str(uuid.uuid4())
        self.trace_id = "0123456789abcdef0123456789abcdef"
        self.span_id = "0123456789abcdef"
        self.parent_span_id = "fedcba9876543210"

    def test_log_event_round_trip_json(self) -> None:
        event = LogEvent(
            event_id=self.event_id,
            timestamp=self.now_utc,
            service_name="api-gateway",
            level="INFO",
            message="GET /api/v1/orders completed with status 200",
            environment="production",
            trace_id=self.trace_id,
            span_id=self.span_id,
            metadata={"status_code": 200, "duration_ms": 14.5},
        )
        raw = event.to_json()
        decoded = json.loads(raw)
        restored = LogEvent.from_dict(decoded)
        self.assertEqual(restored, event)

    def test_log_event_rejects_naive_and_non_utc_timestamps(self) -> None:
        naive = datetime(2026, 1, 1, 12, 0, 0)
        non_utc = datetime(2026, 1, 1, 12, 0, 0, tzinfo=timezone(timedelta(hours=2)))
        for bad_ts in (naive, non_utc):
            with self.subTest(bad_ts=bad_ts):
                with self.assertRaises(ValueError):
                    LogEvent(
                        event_id=self.event_id,
                        timestamp=bad_ts,
                        service_name="api-gateway",
                        level="INFO",
                        message="test",
                        environment="production",
                    )

    def test_log_event_rejects_invalid_level_and_uuid(self) -> None:
        with self.assertRaises(ValueError):
            LogEvent(
                event_id=self.event_id,
                timestamp=self.now_utc,
                service_name="api-gateway",
                level="TRACE",
                message="invalid level",
                environment="production",
            )
        with self.assertRaises(ValueError):
            LogEvent(
                event_id="not-a-uuid",
                timestamp=self.now_utc,
                service_name="api-gateway",
                level="INFO",
                message="bad id",
                environment="production",
            )

    def test_metric_event_round_trip_and_types(self) -> None:
        for metric_type, value in (("Counter", 10), ("Gauge", 42.5), ("Histogram", 123.4)):
            with self.subTest(metric_type=metric_type):
                event = MetricEvent(
                    event_id=str(uuid.uuid4()),
                    timestamp=self.now_utc,
                    service_name="order-service",
                    metric_name="test_metric",
                    metric_type=metric_type,
                    metric_value=value,
                    unit="ms",
                    environment="production",
                    labels={"region": "us-east-1"},
                )
                restored = MetricEvent.from_dict(json.loads(event.to_json()))
                self.assertEqual(restored, event)

    def test_metric_event_validation_errors(self) -> None:
        cases = (
            ("Counter", -1),
            ("Histogram", -0.5),
            ("Gauge", math.nan),
            ("Gauge", math.inf),
            ("Gauge", True),
            ("Summary", 10.0),
        )
        for metric_type, value in cases:
            with self.subTest(metric_type=metric_type, value=value):
                with self.assertRaises(ValueError):
                    MetricEvent(
                        event_id=self.event_id,
                        timestamp=self.now_utc,
                        service_name="order-service",
                        metric_name="cpu_usage_percent",
                        metric_type=metric_type,
                        metric_value=value,
                        unit="percent",
                        environment="production",
                    )

    def test_trace_event_round_trip_and_validation(self) -> None:
        event = TraceEvent(
            event_id=self.event_id,
            timestamp=self.now_utc,
            service_name="payment-service",
            trace_id=self.trace_id,
            span_id=self.span_id,
            parent_span_id=self.parent_span_id,
            operation_name="charge_customer",
            duration_ms=48.2,
            status="OK",
            attributes={"http.status_code": 200},
        )
        restored = TraceEvent.from_dict(json.loads(event.to_json()))
        self.assertEqual(restored, event)

        # Self-referencing parent_span_id must fail.
        with self.assertRaises(ValueError):
            TraceEvent(
                event_id=self.event_id,
                timestamp=self.now_utc,
                service_name="payment-service",
                trace_id=self.trace_id,
                span_id=self.span_id,
                parent_span_id=self.span_id,
                operation_name="charge_customer",
                duration_ms=10.0,
                status="OK",
            )

        # Negative duration and invalid status must fail.
        with self.assertRaises(ValueError):
            TraceEvent(
                event_id=self.event_id,
                timestamp=self.now_utc,
                service_name="payment-service",
                trace_id=self.trace_id,
                span_id=self.span_id,
                parent_span_id=None,
                operation_name="charge_customer",
                duration_ms=-1.0,
                status="OK",
            )
        with self.assertRaises(ValueError):
            TraceEvent(
                event_id=self.event_id,
                timestamp=self.now_utc,
                service_name="payment-service",
                trace_id=self.trace_id,
                span_id=self.span_id,
                parent_span_id=None,
                operation_name="charge_customer",
                duration_ms=5.0,
                status="FAILED",
            )


if __name__ == "__main__":
    unittest.main()

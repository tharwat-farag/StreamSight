"""Unit tests for TelemetryKafkaProducer and EventGeneratorOrchestrator."""

from __future__ import annotations

import json
import unittest
from typing import Any

from services.event_generator.config import Settings
from services.event_generator.kafka_producer import TelemetryKafkaProducer
from services.event_generator.log_generator import LogGenerator
from services.event_generator.metric_generator import MetricGenerator
from services.event_generator.orchestrator import EventGeneratorOrchestrator
from services.event_generator.service_registry import ServiceRegistry
from services.event_generator.trace_generator import TraceGenerator


class _FakeMessage:
    def __init__(self, topic: str, partition: int = 0, offset: int = 0) -> None:
        self._topic = topic
        self._partition = partition
        self._offset = offset

    def topic(self) -> str:
        return self._topic

    def partition(self) -> int:
        return self._partition

    def offset(self) -> int:
        return self._offset


class _FakeProducer:
    def __init__(
        self,
        fail_once_buffer: bool = False,
        fail_delivery: bool = False,
        flush_remaining: int = 0,
    ) -> None:
        self.records: list[dict[str, Any]] = []
        self.poll_calls = 0
        self.flush_calls = 0
        self._fail_once_buffer = fail_once_buffer
        self._fail_delivery = fail_delivery
        self._flush_remaining = flush_remaining
        self._pending_callbacks: list[tuple[Any, _FakeMessage]] = []

    def produce(
        self,
        *,
        topic: str,
        key: bytes,
        value: bytes,
        callback: Any,
    ) -> None:
        if self._fail_once_buffer:
            self._fail_once_buffer = False
            raise BufferError("Local: Queue full")

        offset = len(self.records)
        self.records.append({"topic": topic, "key": key, "value": value})
        msg = _FakeMessage(topic=topic, partition=offset % 3, offset=offset)
        self._pending_callbacks.append((callback, msg))

    def poll(self, _timeout: float) -> int:
        self.poll_calls += 1
        callbacks = list(self._pending_callbacks)
        self._pending_callbacks.clear()
        for callback, msg in callbacks:
            err = "Simulated broker error" if self._fail_delivery else None
            callback(err, msg)
        return len(callbacks)

    def flush(self, _timeout: float) -> int:
        self.flush_calls += 1
        if self._flush_remaining == 0:
            self.poll(0)
        return self._flush_remaining


class TestProducerAndOrchestrator(unittest.TestCase):
    def setUp(self) -> None:
        self.settings = Settings(
            kafka_bootstrap_servers="localhost:29092",
            kafka_topic_logs="telemetry.logs",
            kafka_topic_metrics="telemetry.metrics",
            kafka_topic_traces="telemetry.traces",
            service_count=50,
            events_per_second=100,
        )
        self.registry = ServiceRegistry(service_count=50, seed=42)

    def test_producer_routes_events_and_serializes_utf8_json(self) -> None:
        fake = _FakeProducer()
        producer = TelemetryKafkaProducer(self.settings, producer=fake)

        log_event = LogGenerator(self.registry, seed=1).generate()
        metric_event = MetricGenerator(self.registry, seed=1).generate()
        trace_event = TraceGenerator(self.registry, seed=1).generate_trace()[0]

        producer.publish_log(log_event)
        producer.publish_metric(metric_event)
        producer.publish_trace(trace_event)
        remaining = producer.flush()

        self.assertEqual(remaining, 0)
        self.assertEqual(fake.flush_calls, 1)
        self.assertEqual(producer.delivered_count, 3)
        self.assertEqual(producer.failed_count, 0)
        self.assertEqual(
            [r["topic"] for r in fake.records],
            ["telemetry.logs", "telemetry.metrics", "telemetry.traces"],
        )
        self.assertEqual(fake.records[0]["key"].decode("utf-8"), log_event.event_id)
        self.assertEqual(fake.records[1]["key"].decode("utf-8"), metric_event.event_id)
        self.assertEqual(fake.records[2]["key"].decode("utf-8"), trace_event.trace_id)
        self.assertEqual(
            json.loads(fake.records[1]["value"].decode("utf-8"))["metric_name"],
            metric_event.metric_name,
        )
        self.assertEqual(
            json.loads(fake.records[2]["value"].decode("utf-8"))["trace_id"],
            trace_event.trace_id,
        )

    def test_producer_retries_on_buffer_error(self) -> None:
        fake = _FakeProducer(fail_once_buffer=True)
        producer = TelemetryKafkaProducer(self.settings, producer=fake)
        log_event = LogGenerator(self.registry, seed=2).generate()

        producer.publish_log(log_event)
        producer.flush()

        self.assertEqual(producer.delivered_count, 1)
        self.assertEqual(producer.failed_count, 0)

    def test_producer_tracks_delivery_failures(self) -> None:
        fake = _FakeProducer(fail_delivery=True)
        producer = TelemetryKafkaProducer(self.settings, producer=fake)
        log_event = LogGenerator(self.registry, seed=3).generate()

        producer.publish_log(log_event)
        producer.flush()

        self.assertEqual(producer.delivered_count, 0)
        self.assertEqual(producer.failed_count, 1)
        self.assertEqual(producer.failed_by_topic["telemetry.logs"], 1)

    def test_orchestrator_runs_bounded_and_flushes(self) -> None:
        fake = _FakeProducer()
        producer = TelemetryKafkaProducer(self.settings, producer=fake)
        orchestrator = EventGeneratorOrchestrator(
            self.settings,
            registry=self.registry,
            producer=producer,
            seed=42,
        )

        stats = orchestrator.run(max_events=40)

        self.assertEqual(stats.generated_total, 40)
        self.assertEqual(stats.delivered_total, 40)
        self.assertEqual(stats.failed_total, 0)
        self.assertEqual(stats.undelivered_total, 0)
        self.assertGreater(stats.generated_logs, 0)
        self.assertGreater(stats.generated_metrics, 0)
        self.assertGreater(stats.generated_traces, 0)
        self.assertEqual(fake.flush_calls, 1)

    def test_orchestrator_reports_undelivered_on_flush_timeout(self) -> None:
        fake = _FakeProducer(flush_remaining=3)
        producer = TelemetryKafkaProducer(self.settings, producer=fake)
        orchestrator = EventGeneratorOrchestrator(
            self.settings,
            registry=self.registry,
            producer=producer,
            seed=42,
        )

        stats = orchestrator.run(max_events=5)

        self.assertEqual(stats.undelivered_total, 3)


if __name__ == "__main__":
    unittest.main()

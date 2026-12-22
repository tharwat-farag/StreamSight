"""Integration tests verifying live Kafka publishing and consumption."""

from __future__ import annotations

import json
import socket
import time
import unittest
import uuid

from confluent_kafka import Consumer

from services.event_generator.config import load_settings
from services.event_generator.kafka_producer import TelemetryKafkaProducer
from services.event_generator.log_generator import LogGenerator
from services.event_generator.metric_generator import MetricGenerator
from services.event_generator.service_registry import ServiceRegistry
from services.event_generator.trace_generator import TraceGenerator
from streaming.schemas import LogEvent, MetricEvent, TraceEvent


def _kafka_is_reachable(bootstrap_servers: str, timeout: float = 2.0) -> bool:
    first_server = bootstrap_servers.split(",")[0].strip()
    host, _, port_str = first_server.rpartition(":")
    if not host or not port_str:
        return False
    try:
        with socket.create_connection((host, int(port_str)), timeout=timeout):
            return True
    except OSError:
        return False


class TestKafkaPipelineIntegration(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.settings = load_settings()
        if not _kafka_is_reachable(cls.settings.kafka_bootstrap_servers):
            raise unittest.SkipTest(
                f"Kafka broker not reachable at {cls.settings.kafka_bootstrap_servers}"
            )

    def _consume_for_event_id(
        self,
        topic: str,
        target_event_id: str,
        timeout_seconds: float = 15.0,
    ) -> dict[str, object]:
        consumer = Consumer(
            {
                "bootstrap.servers": self.settings.kafka_bootstrap_servers,
                "group.id": f"streamsight-it-{uuid.uuid4().hex[:8]}",
                "auto.offset.reset": "earliest",
                "enable.auto.commit": False,
            }
        )
        consumer.subscribe([topic])
        deadline = time.monotonic() + timeout_seconds
        try:
            while time.monotonic() < deadline:
                msg = consumer.poll(0.5)
                if msg is None:
                    continue
                if msg.error():
                    continue
                raw = msg.value()
                if raw is None:
                    continue
                try:
                    payload = json.loads(raw.decode("utf-8"))
                except (UnicodeDecodeError, json.JSONDecodeError):
                    continue
                if isinstance(payload, dict) and payload.get("event_id") == target_event_id:
                    return payload
        finally:
            consumer.close()
        self.fail(f"Did not consume event_id={target_event_id} from topic={topic}")

    def test_publish_and_consume_all_three_telemetry_types(self) -> None:
        registry = ServiceRegistry(service_count=self.settings.service_count, seed=101)
        log_event = LogGenerator(registry, seed=101).generate()
        metric_event = MetricGenerator(registry, seed=101).generate()
        trace_event = TraceGenerator(registry, seed=101).generate_trace()[0]

        producer = TelemetryKafkaProducer(self.settings)
        producer.publish_log(log_event)
        producer.publish_metric(metric_event)
        producer.publish_trace(trace_event)
        remaining = producer.flush(timeout=10.0)

        self.assertEqual(remaining, 0)
        self.assertEqual(producer.delivered_count, 3)
        self.assertEqual(producer.failed_count, 0)

        consumed_log = self._consume_for_event_id(
            self.settings.kafka_topic_logs, log_event.event_id
        )
        consumed_metric = self._consume_for_event_id(
            self.settings.kafka_topic_metrics, metric_event.event_id
        )
        consumed_trace = self._consume_for_event_id(
            self.settings.kafka_topic_traces, trace_event.event_id
        )

        self.assertEqual(LogEvent.from_dict(consumed_log).event_id, log_event.event_id)
        self.assertEqual(
            MetricEvent.from_dict(consumed_metric).event_id, metric_event.event_id
        )
        self.assertEqual(
            TraceEvent.from_dict(consumed_trace).event_id, trace_event.event_id
        )


if __name__ == "__main__":
    unittest.main()

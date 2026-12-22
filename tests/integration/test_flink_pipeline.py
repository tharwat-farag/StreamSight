"""Integration tests verifying Flink cluster health and end-to-end Kafka flow."""

from __future__ import annotations

import json
import socket
import time
import unittest
import urllib.request
import uuid
from datetime import datetime, timezone

from confluent_kafka import Consumer, Producer, TopicPartition
from confluent_kafka.admin import AdminClient

from services.event_generator.config import load_settings
from services.event_generator.kafka_producer import TelemetryKafkaProducer
from services.event_generator.log_generator import LogGenerator
from services.event_generator.metric_generator import MetricGenerator
from services.event_generator.service_registry import ServiceRegistry
from services.event_generator.trace_generator import TraceGenerator

_FLINK_OVERVIEW_URL = "http://localhost:8082/overview"
_EXPECTED_TOPICS = (
    "processed.logs",
    "processed.metrics",
    "processed.traces",
    "analytics.log_aggregates",
    "analytics.metric_aggregates",
    "analytics.trace_aggregates",
    "telemetry.logs.dlq",
    "telemetry.metrics.dlq",
    "telemetry.traces.dlq",
)


def _port_open(host: str, port: int, timeout: float = 2.0) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


class TestFlinkPipelineIntegration(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.settings = load_settings()
        if not _port_open("localhost", 29092):
            raise unittest.SkipTest("Kafka broker not reachable at localhost:29092")
        if not _port_open("localhost", 8082):
            raise unittest.SkipTest("Flink Web UI not reachable at localhost:8082")

    def _get_end_offsets(self, topic: str) -> dict[int, int]:
        consumer = Consumer(
            {
                "bootstrap.servers": self.settings.kafka_bootstrap_servers,
                "group.id": f"flink-it-wm-{uuid.uuid4().hex[:8]}",
            }
        )
        try:
            return {
                p: consumer.get_watermark_offsets(TopicPartition(topic, p), timeout=5.0)[1]
                for p in range(3)
            }
        finally:
            consumer.close()

    def _wait_for_match(
        self,
        topic: str,
        start_offsets: dict[int, int],
        predicate,
        timeout_seconds: float = 25.0,
    ) -> dict[str, object]:
        consumer = Consumer(
            {
                "bootstrap.servers": self.settings.kafka_bootstrap_servers,
                "group.id": f"flink-it-{uuid.uuid4().hex[:8]}",
                "enable.auto.commit": False,
            }
        )
        consumer.assign([TopicPartition(topic, p, off) for p, off in start_offsets.items()])
        deadline = time.monotonic() + timeout_seconds
        try:
            while time.monotonic() < deadline:
                msg = consumer.poll(0.5)
                if msg is None or msg.error():
                    continue
                payload = json.loads(msg.value().decode("utf-8"))
                if predicate(payload):
                    return payload
        finally:
            consumer.close()
        self.fail(f"Timed out waiting for matching event in topic={topic}")

    def test_flink_cluster_and_topics_ready(self) -> None:
        with urllib.request.urlopen(_FLINK_OVERVIEW_URL, timeout=5) as resp:
            overview = json.loads(resp.read().decode("utf-8"))
        self.assertGreaterEqual(overview["taskmanagers"], 1)
        self.assertGreaterEqual(overview["slots-total"], 1)

        md = AdminClient({"bootstrap.servers": self.settings.kafka_bootstrap_servers}).list_topics(
            timeout=5
        )
        for topic in _EXPECTED_TOPICS:
            self.assertIn(topic, md.topics)

    def test_flink_processes_valid_and_routes_invalid_to_dlq(self) -> None:
        with urllib.request.urlopen("http://localhost:8082/jobs/overview", timeout=5) as resp:
            jobs_overview = json.loads(resp.read().decode("utf-8"))
        running = [j for j in jobs_overview.get("jobs", []) if j.get("state") == "RUNNING"]
        if not running:
            self.skipTest("No RUNNING Flink job currently submitted")

        proc_log_offsets = self._get_end_offsets("processed.logs")
        proc_metric_offsets = self._get_end_offsets("processed.metrics")
        proc_trace_offsets = self._get_end_offsets("processed.traces")
        dlq_log_offsets = self._get_end_offsets("telemetry.logs.dlq")

        registry = ServiceRegistry(service_count=self.settings.service_count, seed=303)
        log_ev = LogGenerator(registry, seed=303).generate()
        metric_ev = MetricGenerator(registry, seed=303).generate()
        trace_ev = TraceGenerator(registry, seed=303).generate_trace()[0]

        producer = TelemetryKafkaProducer(self.settings)
        producer.publish_log(log_ev)
        producer.publish_metric(metric_ev)
        producer.publish_trace(trace_ev)
        self.assertEqual(producer.flush(10.0), 0)

        marker = f"invalid-it-{uuid.uuid4().hex[:8]}"
        raw_producer = Producer({"bootstrap.servers": self.settings.kafka_bootstrap_servers})
        raw_producer.produce(
            self.settings.kafka_topic_logs,
            key=marker.encode("utf-8"),
            value=f'{{"broken": "{marker}"'.encode("utf-8"),
        )
        self.assertEqual(raw_producer.flush(10.0), 0)

        processed_log = self._wait_for_match(
            "processed.logs",
            proc_log_offsets,
            lambda d: d.get("event_id") == log_ev.event_id,
        )
        self.assertEqual(processed_log["processing_stage"], "enriched")
        self.assertEqual(processed_log["enrichment_status"], "matched")

        processed_metric = self._wait_for_match(
            "processed.metrics",
            proc_metric_offsets,
            lambda d: d.get("event_id") == metric_ev.event_id,
        )
        self.assertEqual(processed_metric["source_topic"], self.settings.kafka_topic_metrics)

        processed_trace = self._wait_for_match(
            "processed.traces",
            proc_trace_offsets,
            lambda d: d.get("event_id") == trace_ev.event_id,
        )
        self.assertEqual(processed_trace["trace_id"], trace_ev.trace_id)

        dlq_record = self._wait_for_match(
            "telemetry.logs.dlq",
            dlq_log_offsets,
            lambda d: marker in str(d.get("raw_payload", "")),
        )
        self.assertIn("Malformed JSON", str(dlq_record.get("error_reason", "")))
        self.assertEqual(dlq_record["source_topic"], self.settings.kafka_topic_logs)
        self.assertIsInstance(
            datetime.fromisoformat(str(dlq_record["failed_at"])),
            datetime,
        )


if __name__ == "__main__":
    unittest.main()

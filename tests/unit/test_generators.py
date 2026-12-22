"""Unit tests for service registry and telemetry event generators."""

from __future__ import annotations

import json
import unittest
from datetime import timedelta

from services.event_generator.log_generator import LogGenerator
from services.event_generator.metric_generator import MetricGenerator
from services.event_generator.service_registry import ServiceRegistry
from services.event_generator.trace_generator import TraceGenerator
from streaming.schemas import LOG_LEVELS, METRIC_TYPES, TRACE_STATUSES


class TestServiceRegistryAndGenerators(unittest.TestCase):
    def test_service_registry_50_unique_services(self) -> None:
        registry = ServiceRegistry(service_count=50, seed=42)
        services = registry.get_all_services()
        self.assertEqual(len(services), 50)
        self.assertEqual(len({s.service_id for s in services}), 50)
        self.assertEqual(len({s.service_name for s in services}), 50)

    def test_service_registry_handles_above_predefined_count(self) -> None:
        registry = ServiceRegistry(service_count=75, seed=7)
        services = registry.get_all_services()
        self.assertEqual(len(services), 75)
        self.assertEqual(len({s.service_id for s in services}), 75)
        self.assertEqual(len({s.service_name for s in services}), 75)

    def test_service_registry_rejects_invalid_count(self) -> None:
        for bad_count in (0, -3):
            with self.assertRaises(ValueError):
                ServiceRegistry(service_count=bad_count)

    def test_log_generator_produces_valid_diverse_events(self) -> None:
        registry = ServiceRegistry(service_count=50, seed=42)
        generator = LogGenerator(registry, seed=42)
        events = [generator.generate() for _ in range(300)]

        event_ids = {e.event_id for e in events}
        self.assertEqual(len(event_ids), 300)

        levels_seen = {e.level for e in events}
        self.assertTrue(levels_seen.issubset(set(LOG_LEVELS)))
        self.assertGreaterEqual(len(levels_seen), 4)

        info_count = sum(1 for e in events if e.level == "INFO")
        error_count = sum(1 for e in events if e.level in ("ERROR", "CRITICAL"))
        self.assertGreater(info_count, error_count)

        for event in events[:10]:
            self.assertIn(event.service_name, registry.service_names)
            self.assertEqual(event.timestamp.utcoffset(), timedelta(0))
            json.loads(event.to_json())

    def test_metric_generator_types_and_monotonic_counter(self) -> None:
        registry = ServiceRegistry(service_count=10, seed=123)
        generator = MetricGenerator(registry, seed=123)
        svc = registry.get_all_services()[0]

        counter_values = [
            generator.generate(service=svc, metric_name="request_count").metric_value
            for _ in range(10)
        ]
        for prev, curr in zip(counter_values, counter_values[1:]):
            self.assertGreater(curr, prev)

        sample = [generator.generate() for _ in range(150)]
        types_seen = {m.metric_type for m in sample}
        self.assertEqual(types_seen, set(METRIC_TYPES))
        for metric in sample:
            self.assertIn(metric.service_name, registry.service_names)
            self.assertEqual(metric.timestamp.utcoffset(), timedelta(0))
            json.loads(metric.to_json())

    def test_trace_generator_parent_child_consistency(self) -> None:
        registry = ServiceRegistry(service_count=50, seed=99)
        generator = TraceGenerator(registry, seed=99)

        for _ in range(25):
            spans = generator.generate_trace(error_rate=0.2)
            self.assertGreaterEqual(len(spans), 3)

            trace_ids = {s.trace_id for s in spans}
            self.assertEqual(len(trace_ids), 1)

            span_ids = [s.span_id for s in spans]
            self.assertEqual(len(set(span_ids)), len(spans))

            by_span_id = {s.span_id: s for s in spans}
            roots = [s for s in spans if s.parent_span_id is None]
            self.assertEqual(len(roots), 1)

            for span in spans:
                self.assertIn(span.status, TRACE_STATUSES)
                self.assertIn(span.service_name, registry.service_names)
                self.assertEqual(span.timestamp.utcoffset(), timedelta(0))
                if span.parent_span_id is not None:
                    parent = by_span_id[span.parent_span_id]
                    self.assertGreaterEqual(parent.duration_ms, span.duration_ms)
                    if span.status == "ERROR":
                        self.assertEqual(parent.status, "ERROR")
                json.loads(span.to_json())

    def test_trace_generator_works_with_small_registry(self) -> None:
        registry = ServiceRegistry(service_count=2, seed=5)
        generator = TraceGenerator(registry, seed=5)
        spans = generator.generate_trace()
        self.assertGreaterEqual(len(spans), 3)
        for span in spans:
            self.assertIn(span.service_name, registry.service_names)


if __name__ == "__main__":
    unittest.main()

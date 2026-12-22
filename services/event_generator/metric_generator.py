"""Realistic system and application metric generator for StreamSight."""

from __future__ import annotations

import random
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone

from services.event_generator.service_registry import ServiceRegistry, SimulatedService
from streaming.schemas.metric_schema import MetricEvent


@dataclass(frozen=True)
class _MetricSpec:
    name: str
    metric_type: str
    unit: str


_METRIC_SPECS: tuple[_MetricSpec, ...] = (
    _MetricSpec("cpu_usage_percent", "Gauge", "percent"),
    _MetricSpec("memory_usage_percent", "Gauge", "percent"),
    _MetricSpec("request_count", "Counter", "requests"),
    _MetricSpec("request_latency_ms", "Histogram", "ms"),
    _MetricSpec("error_rate_percent", "Gauge", "percent"),
    _MetricSpec("active_connections", "Gauge", "connections"),
    _MetricSpec("database_query_duration_ms", "Histogram", "ms"),
    _MetricSpec("queue_size", "Gauge", "messages"),
)


class MetricGenerator:
    """Generates realistic Counter, Gauge, and Histogram MetricEvent objects."""

    def __init__(self, registry: ServiceRegistry, seed: int | None = None) -> None:
        self._registry = registry
        self._rng = random.Random(seed)
        self._request_counters: dict[str, int] = {}
        self._cpu_baseline: dict[str, float] = {}
        self._mem_baseline: dict[str, float] = {}
        self._conn_baseline: dict[str, int] = {}

        for svc in self._registry.get_all_services():
            self._request_counters[svc.service_name] = self._rng.randint(100, 5000)
            self._cpu_baseline[svc.service_name] = self._rng.uniform(15.0, 55.0)
            self._mem_baseline[svc.service_name] = self._rng.uniform(30.0, 72.0)
            self._conn_baseline[svc.service_name] = self._rng.randint(10, 120)

    def _compute_value(self, svc: SimulatedService, spec: _MetricSpec) -> int | float:
        name = spec.name
        is_spike = self._rng.random() < 0.08

        if name == "cpu_usage_percent":
            base = self._cpu_baseline[svc.service_name]
            delta = self._rng.uniform(18.0, 38.0) if is_spike else self._rng.uniform(-8.0, 10.0)
            return round(min(99.5, max(1.0, base + delta)), 2)

        if name == "memory_usage_percent":
            base = self._mem_baseline[svc.service_name]
            delta = self._rng.uniform(10.0, 22.0) if is_spike else self._rng.uniform(-4.0, 5.0)
            return round(min(98.5, max(10.0, base + delta)), 2)

        if name == "request_count":
            increment = self._rng.randint(25, 120) if is_spike else self._rng.randint(1, 25)
            new_total = self._request_counters.get(svc.service_name, 0) + increment
            self._request_counters[svc.service_name] = new_total
            return new_total

        if name == "request_latency_ms":
            if is_spike:
                return round(self._rng.uniform(350.0, 1600.0), 2)
            return round(max(2.0, self._rng.gauss(45.0, 18.0)), 2)

        if name == "error_rate_percent":
            if is_spike:
                return round(self._rng.uniform(4.0, 18.0), 2)
            return round(max(0.0, self._rng.uniform(0.0, 2.2)), 2)

        if name == "active_connections":
            base = self._conn_baseline[svc.service_name]
            delta = self._rng.randint(40, 150) if is_spike else self._rng.randint(-8, 15)
            return max(1, base + delta)

        if name == "database_query_duration_ms":
            if is_spike:
                return round(self._rng.uniform(180.0, 950.0), 2)
            return round(max(1.0, self._rng.gauss(18.0, 8.0)), 2)

        # queue_size
        if is_spike:
            return self._rng.randint(200, 1200)
        return self._rng.randint(0, 65)

    def generate(
        self,
        service: SimulatedService | None = None,
        metric_name: str | None = None,
    ) -> MetricEvent:
        """Generate a single realistic MetricEvent."""
        svc = service if service is not None else self._registry.get_random_service()

        if metric_name is None:
            spec = self._rng.choice(_METRIC_SPECS)
        else:
            matches = [item for item in _METRIC_SPECS if item.name == metric_name]
            if not matches:
                raise ValueError(f"Unsupported metric_name: {metric_name}")
            spec = matches[0]

        value = self._compute_value(svc, spec)
        labels = {
            "service_id": svc.service_id,
            "region": svc.region,
            "version": svc.version,
        }

        return MetricEvent(
            event_id=str(uuid.uuid4()),
            timestamp=datetime.now(timezone.utc),
            service_name=svc.service_name,
            metric_name=spec.name,
            metric_type=spec.metric_type,
            metric_value=value,
            unit=spec.unit,
            environment=svc.environment,
            labels=labels,
        )

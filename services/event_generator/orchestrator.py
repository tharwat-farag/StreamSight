"""Event generation orchestrator coordinating generators and Kafka publishing."""

from __future__ import annotations

import logging
import random
import threading
import time
from collections import deque
from dataclasses import dataclass

from services.event_generator.config import Settings
from services.event_generator.kafka_producer import TelemetryKafkaProducer
from services.event_generator.log_generator import LogGenerator
from services.event_generator.metric_generator import MetricGenerator
from services.event_generator.service_registry import ServiceRegistry, SimulatedService
from services.event_generator.trace_generator import TraceGenerator
from streaming.schemas.trace_schema import TraceEvent

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class OrchestratorStats:
    """Summary metrics reported after an orchestrator run completes."""

    generated_logs: int
    generated_metrics: int
    generated_traces: int
    generated_total: int
    delivered_total: int
    failed_total: int
    undelivered_total: int
    delivered_by_topic: dict[str, int]
    elapsed_seconds: float
    events_per_second_actual: float


class EventGeneratorOrchestrator:
    """Generates logs, metrics, and traces at a target total event rate."""

    def __init__(
        self,
        settings: Settings,
        *,
        registry: ServiceRegistry | None = None,
        log_generator: LogGenerator | None = None,
        metric_generator: MetricGenerator | None = None,
        trace_generator: TraceGenerator | None = None,
        producer: TelemetryKafkaProducer | None = None,
        seed: int | None = None,
        report_interval_seconds: float = 5.0,
    ) -> None:
        self._settings = settings
        self._rng = random.Random(seed)
        self._registry = registry or ServiceRegistry(
            service_count=settings.service_count, seed=seed
        )
        self._log_generator = log_generator or LogGenerator(self._registry, seed=seed)
        self._metric_generator = metric_generator or MetricGenerator(
            self._registry, seed=seed
        )
        self._trace_generator = trace_generator or TraceGenerator(
            self._registry, seed=seed
        )
        self._producer = producer or TelemetryKafkaProducer(settings)
        self._report_interval_seconds = report_interval_seconds

        self._stop_event = threading.Event()
        self._pending_spans: deque[TraceEvent] = deque()
        self._service_cycle: deque[SimulatedService] = deque()

        self._generated_logs = 0
        self._generated_metrics = 0
        self._generated_traces = 0

    def request_stop(self) -> None:
        """Signal the orchestrator loop to stop gracefully."""
        self._stop_event.set()

    def _next_service(self) -> SimulatedService:
        # Shuffled cycle ensures balanced coverage across all simulated services.
        if not self._service_cycle:
            services = list(self._registry.get_all_services())
            self._rng.shuffle(services)
            self._service_cycle.extend(services)
        return self._service_cycle.popleft()

    def _emit_next_event(self) -> None:
        if self._pending_spans:
            span = self._pending_spans.popleft()
            self._producer.publish_trace(span)
            self._generated_traces += 1
            return

        roll = self._rng.random()
        if roll < 0.50:
            event = self._log_generator.generate(service=self._next_service())
            self._producer.publish_log(event)
            self._generated_logs += 1
        elif roll < 0.85:
            event = self._metric_generator.generate(service=self._next_service())
            self._producer.publish_metric(event)
            self._generated_metrics += 1
        else:
            spans = self._trace_generator.generate_trace()
            self._pending_spans.extend(spans)
            span = self._pending_spans.popleft()
            self._producer.publish_trace(span)
            self._generated_traces += 1

    def _build_stats(self, elapsed: float, undelivered_total: int) -> OrchestratorStats:
        generated_total = (
            self._generated_logs + self._generated_metrics + self._generated_traces
        )
        actual_rate = generated_total / elapsed if elapsed > 0 else 0.0
        return OrchestratorStats(
            generated_logs=self._generated_logs,
            generated_metrics=self._generated_metrics,
            generated_traces=self._generated_traces,
            generated_total=generated_total,
            delivered_total=self._producer.delivered_count,
            failed_total=self._producer.failed_count,
            undelivered_total=undelivered_total,
            delivered_by_topic=self._producer.delivered_by_topic,
            elapsed_seconds=round(elapsed, 3),
            events_per_second_actual=round(actual_rate, 2),
        )

    def run(
        self,
        *,
        max_events: int | None = None,
        duration_seconds: float | None = None,
        flush_timeout: float = 10.0,
    ) -> OrchestratorStats:
        """Run the event generation loop until interrupted or bounded limit reached."""
        if max_events is not None and max_events <= 0:
            raise ValueError("max_events must be > 0 when provided")
        if duration_seconds is not None and duration_seconds <= 0:
            raise ValueError("duration_seconds must be > 0 when provided")

        interval = 1.0 / self._settings.events_per_second
        start_time = time.monotonic()
        next_emit_time = start_time
        next_report_time = start_time + self._report_interval_seconds

        logger.info(
            "Starting StreamSight event generator | services=%d | target_rate=%d events/sec (total)",
            self._registry.service_count,
            self._settings.events_per_second,
        )

        undelivered_total = 0
        try:
            while not self._stop_event.is_set():
                now = time.monotonic()
                if duration_seconds is not None and (now - start_time) >= duration_seconds:
                    break

                self._emit_next_event()
                generated_total = (
                    self._generated_logs
                    + self._generated_metrics
                    + self._generated_traces
                )

                if max_events is not None and generated_total >= max_events:
                    break

                now = time.monotonic()
                if now >= next_report_time:
                    elapsed = now - start_time
                    logger.info(
                        "Progress | generated=%d (logs=%d, metrics=%d, traces=%d) | delivered=%d | failed=%d | rate=%.2f/s",
                        generated_total,
                        self._generated_logs,
                        self._generated_metrics,
                        self._generated_traces,
                        self._producer.delivered_count,
                        self._producer.failed_count,
                        generated_total / elapsed if elapsed > 0 else 0.0,
                    )
                    next_report_time = now + self._report_interval_seconds

                next_emit_time += interval
                sleep_duration = next_emit_time - time.monotonic()
                if sleep_duration > 0:
                    self._stop_event.wait(timeout=sleep_duration)
                elif sleep_duration < -1.0:
                    # Reset pacing if the loop falls significantly behind to avoid bursting.
                    next_emit_time = time.monotonic()
        except KeyboardInterrupt:
            logger.info("Interrupt received; shutting down gracefully...")
        finally:
            logger.info("Flushing outstanding Kafka messages...")
            undelivered_total = self._producer.flush(timeout=flush_timeout)
            if undelivered_total > 0:
                logger.error(
                    "%d event(s) remained undelivered after flush timeout",
                    undelivered_total,
                )

        stats = self._build_stats(time.monotonic() - start_time, undelivered_total)
        logger.info(
            "Shutdown complete | generated=%d (logs=%d, metrics=%d, traces=%d) | "
            "delivered=%d | failed=%d | undelivered=%d | elapsed=%.2fs | "
            "actual_rate=%.2f events/s | topics=%s",
            stats.generated_total,
            stats.generated_logs,
            stats.generated_metrics,
            stats.generated_traces,
            stats.delivered_total,
            stats.failed_total,
            stats.undelivered_total,
            stats.elapsed_seconds,
            stats.events_per_second_actual,
            stats.delivered_by_topic,
        )
        return stats

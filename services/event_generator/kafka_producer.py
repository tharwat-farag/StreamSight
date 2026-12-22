"""Reusable Kafka producer for StreamSight telemetry events."""

from __future__ import annotations

import logging
from collections import Counter
from typing import Any

from confluent_kafka import KafkaException, Message, Producer

from services.event_generator.config import Settings
from streaming.schemas.log_schema import LogEvent
from streaming.schemas.metric_schema import MetricEvent
from streaming.schemas.trace_schema import TraceEvent

logger = logging.getLogger(__name__)


class TelemetryKafkaProducer:
    """Publishes validated JSON telemetry events to configured Kafka topics."""

    def __init__(
        self,
        settings: Settings,
        producer: Any | None = None,
    ) -> None:
        self._settings = settings
        if producer is not None:
            self._producer = producer
        else:
            self._producer = Producer(
                {
                    "bootstrap.servers": settings.kafka_bootstrap_servers,
                    "client.id": "streamsight-event-generator",
                    "acks": "all",
                }
            )
        self._delivered_count = 0
        self._failed_count = 0
        self._delivered_by_topic: Counter[str] = Counter()
        self._failed_by_topic: Counter[str] = Counter()

    @property
    def delivered_count(self) -> int:
        """Total number of events confirmed delivered by Kafka."""
        return self._delivered_count

    @property
    def failed_count(self) -> int:
        """Total number of events that failed delivery."""
        return self._failed_count

    @property
    def delivered_by_topic(self) -> dict[str, int]:
        """Snapshot of delivered event counts keyed by Kafka topic."""
        return dict(self._delivered_by_topic)

    @property
    def failed_by_topic(self) -> dict[str, int]:
        """Snapshot of failed event counts keyed by Kafka topic."""
        return dict(self._failed_by_topic)

    def _delivery_callback(self, err: Any, msg: Message | None) -> None:
        topic = msg.topic() if msg is not None else "unknown"
        if err is not None:
            self._failed_count += 1
            self._failed_by_topic[topic] += 1
            logger.error("Kafka delivery failed for topic=%s: %s", topic, err)
            return

        self._delivered_count += 1
        self._delivered_by_topic[topic] += 1
        if msg is not None:
            logger.debug(
                "Delivered event to topic=%s partition=%s offset=%s",
                msg.topic(),
                msg.partition(),
                msg.offset(),
            )

    def _publish(self, topic: str, key: str, payload_json: str) -> None:
        key_bytes = key.encode("utf-8")
        value_bytes = payload_json.encode("utf-8")

        try:
            self._producer.produce(
                topic=topic,
                key=key_bytes,
                value=value_bytes,
                callback=self._delivery_callback,
            )
        except BufferError:
            # Local producer queue is full; poll to drain delivery callbacks and retry once.
            logger.warning(
                "Kafka producer queue full for topic=%s; polling before retry", topic
            )
            self._producer.poll(0.5)
            try:
                self._producer.produce(
                    topic=topic,
                    key=key_bytes,
                    value=value_bytes,
                    callback=self._delivery_callback,
                )
            except Exception as exc:
                self._failed_count += 1
                self._failed_by_topic[topic] += 1
                logger.error(
                    "Failed to enqueue event for topic=%s after retry: %s", topic, exc
                )
                raise
        except KafkaException as exc:
            self._failed_count += 1
            self._failed_by_topic[topic] += 1
            logger.error("Kafka error producing event to topic=%s: %s", topic, exc)
            raise

        # Serve completed delivery callbacks without blocking on each message.
        self._producer.poll(0)

    def publish_log(self, event: LogEvent) -> None:
        """Serialize and enqueue a LogEvent onto the logs topic."""
        self._publish(
            topic=self._settings.kafka_topic_logs,
            key=event.event_id,
            payload_json=event.to_json(),
        )

    def publish_metric(self, event: MetricEvent) -> None:
        """Serialize and enqueue a MetricEvent onto the metrics topic."""
        self._publish(
            topic=self._settings.kafka_topic_metrics,
            key=event.event_id,
            payload_json=event.to_json(),
        )

    def publish_trace(self, event: TraceEvent) -> None:
        """Serialize and enqueue a TraceEvent keyed by trace_id for partition locality."""
        self._publish(
            topic=self._settings.kafka_topic_traces,
            key=event.trace_id,
            payload_json=event.to_json(),
        )

    def flush(self, timeout: float = 10.0) -> int:
        """Flush queued messages and return any undelivered message count."""
        remaining = self._producer.flush(timeout)
        if remaining > 0:
            logger.error(
                "Kafka flush timed out with %d undelivered message(s)", remaining
            )
        return remaining

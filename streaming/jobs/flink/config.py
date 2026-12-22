"""Configuration for the StreamSight Apache Flink telemetry pipeline."""

from __future__ import annotations

import os
from dataclasses import dataclass

_VALID_OFFSET_MODES: tuple[str, ...] = ("earliest", "latest")


class FlinkConfigError(ValueError):
    """Raised when Flink job configuration is invalid."""


@dataclass(frozen=True)
class FlinkJobConfig:
    """Immutable configuration for the StreamSight Flink job."""

    kafka_bootstrap_servers: str = "kafka:9092"
    consumer_group: str = "streamsight-flink-dev-v1"
    offset_init: str = "latest"

    raw_logs_topic: str = "telemetry.logs"
    raw_metrics_topic: str = "telemetry.metrics"
    raw_traces_topic: str = "telemetry.traces"

    processed_logs_topic: str = "processed.logs"
    processed_metrics_topic: str = "processed.metrics"
    processed_traces_topic: str = "processed.traces"

    log_aggregates_topic: str = "analytics.log_aggregates"
    metric_aggregates_topic: str = "analytics.metric_aggregates"
    trace_aggregates_topic: str = "analytics.trace_aggregates"

    logs_dlq_topic: str = "telemetry.logs.dlq"
    metrics_dlq_topic: str = "telemetry.metrics.dlq"
    traces_dlq_topic: str = "telemetry.traces.dlq"

    checkpoint_interval_ms: int = 10_000
    checkpoint_dir: str = "file:///tmp/flink-checkpoints"

    window_size_seconds: int = 60
    watermark_delay_seconds: int = 10
    watermark_idleness_seconds: int = 5
    allowed_lateness_seconds: int = 15

    service_count: int = 50
    parallelism: int = 1

    def __post_init__(self) -> None:
        if not self.kafka_bootstrap_servers.strip():
            raise FlinkConfigError("kafka_bootstrap_servers must not be empty")
        if not self.consumer_group.strip():
            raise FlinkConfigError("consumer_group must not be empty")
        if self.offset_init not in _VALID_OFFSET_MODES:
            raise FlinkConfigError(
                f"offset_init must be one of {_VALID_OFFSET_MODES}, got {self.offset_init!r}"
            )
        if not self.checkpoint_dir.strip():
            raise FlinkConfigError("checkpoint_dir must not be empty")

        for field_name in (
            "checkpoint_interval_ms",
            "window_size_seconds",
            "watermark_delay_seconds",
            "watermark_idleness_seconds",
            "allowed_lateness_seconds",
            "service_count",
            "parallelism",
        ):
            value = getattr(self, field_name)
            if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
                raise FlinkConfigError(
                    f"{field_name} must be a positive integer, got {value!r}"
                )

        all_topics = (
            self.raw_logs_topic,
            self.raw_metrics_topic,
            self.raw_traces_topic,
            self.processed_logs_topic,
            self.processed_metrics_topic,
            self.processed_traces_topic,
            self.log_aggregates_topic,
            self.metric_aggregates_topic,
            self.trace_aggregates_topic,
            self.logs_dlq_topic,
            self.metrics_dlq_topic,
            self.traces_dlq_topic,
        )
        if any(not t.strip() for t in all_topics):
            raise FlinkConfigError("All Kafka topic names must be non-empty")
        if len(set(all_topics)) != len(all_topics):
            raise FlinkConfigError("All configured Kafka topic names must be distinct")


def _parse_int_env(name: str, default: int) -> int:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    try:
        return int(raw.strip())
    except ValueError as exc:
        raise FlinkConfigError(
            f"Environment variable {name} must be an integer, got {raw!r}"
        ) from exc


def load_flink_config() -> FlinkJobConfig:
    """Load FlinkJobConfig from environment variables with safe defaults."""
    return FlinkJobConfig(
        kafka_bootstrap_servers=os.getenv("FLINK_KAFKA_BOOTSTRAP_SERVERS", "kafka:9092").strip(),
        consumer_group=os.getenv("FLINK_CONSUMER_GROUP", "streamsight-flink-dev-v1").strip(),
        offset_init=os.getenv("FLINK_OFFSET_INIT", "latest").strip().lower(),
        raw_logs_topic=os.getenv("KAFKA_TOPIC_LOGS", "telemetry.logs").strip(),
        raw_metrics_topic=os.getenv("KAFKA_TOPIC_METRICS", "telemetry.metrics").strip(),
        raw_traces_topic=os.getenv("KAFKA_TOPIC_TRACES", "telemetry.traces").strip(),
        checkpoint_interval_ms=_parse_int_env("FLINK_CHECKPOINT_INTERVAL_MS", 10_000),
        checkpoint_dir=os.getenv("FLINK_CHECKPOINT_DIR", "file:///tmp/flink-checkpoints").strip(),
        window_size_seconds=_parse_int_env("FLINK_WINDOW_SIZE_SECONDS", 60),
        watermark_delay_seconds=_parse_int_env("FLINK_WATERMARK_DELAY_SECONDS", 10),
        watermark_idleness_seconds=_parse_int_env("FLINK_WATERMARK_IDLENESS_SECONDS", 5),
        allowed_lateness_seconds=_parse_int_env("FLINK_ALLOWED_LATENESS_SECONDS", 15),
        service_count=_parse_int_env("SERVICE_COUNT", 50),
        parallelism=_parse_int_env("FLINK_PARALLELISM", 1),
    )

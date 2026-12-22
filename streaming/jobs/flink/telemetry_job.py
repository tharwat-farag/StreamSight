"""Main Apache Flink DataStream job for StreamSight real-time telemetry processing."""

from __future__ import annotations

import json
import logging
from typing import Any, Callable, Iterable

from pyflink.common import Duration, Time, Types, WatermarkStrategy
from pyflink.common.watermark_strategy import TimestampAssigner
from pyflink.datastream import (
    CheckpointingMode,
    RuntimeContext,
    StreamExecutionEnvironment,
)
from pyflink.datastream.functions import ProcessWindowFunction
from pyflink.datastream.window import TumblingEventTimeWindows

from streaming.jobs.flink.aggregations import (
    aggregate_logs,
    aggregate_metrics,
    aggregate_traces,
)
from streaming.jobs.flink.config import FlinkJobConfig, load_flink_config
from streaming.jobs.flink.enrichments import build_service_metadata_map, enrich_event
from streaming.jobs.flink.kafka_sinks import build_kafka_sink
from streaming.jobs.flink.kafka_sources import build_kafka_source
from streaming.jobs.flink.transformations import (
    transform_log,
    transform_metric,
    transform_trace,
)
from streaming.jobs.flink.validators import (
    ValidationResult,
    build_dlq_record,
    validate_log_json,
    validate_metric_json,
    validate_trace_json,
)

logger = logging.getLogger(__name__)


class _EventTimestampAssigner(TimestampAssigner):
    def extract_timestamp(self, value: str, record_timestamp: int) -> int:  # noqa: ARG002
        import json as _json
        from datetime import datetime as _dt
        from datetime import timezone as _tz

        payload = _json.loads(value)
        raw_ts = payload["timestamp"]
        normalized = raw_ts[:-1] + "+00:00" if raw_ts.endswith("Z") else raw_ts
        dt = _dt.fromisoformat(normalized).astimezone(_tz.utc)
        return int(dt.timestamp() * 1000)


class _LogWindowAggregator(ProcessWindowFunction):
    def open(self, runtime_context: RuntimeContext) -> None:  # noqa: ARG002
        pass

    def process(
        self,
        key: str,
        context: ProcessWindowFunction.Context,
        elements: Iterable[str],
    ) -> Iterable[str]:
        events = [json.loads(item) for item in elements]
        window = context.window()
        result = aggregate_logs(window.start, window.end, key, events)
        yield json.dumps(result, allow_nan=False)


class _MetricWindowAggregator(ProcessWindowFunction):
    def open(self, runtime_context: RuntimeContext) -> None:  # noqa: ARG002
        pass

    def process(
        self,
        key: tuple[str, str, str],
        context: ProcessWindowFunction.Context,
        elements: Iterable[str],
    ) -> Iterable[str]:
        events = [json.loads(item) for item in elements]
        service_name, metric_name, metric_type = key
        unit = events[0].get("unit", "unknown") if events else "unknown"
        window = context.window()
        result = aggregate_metrics(
            window.start,
            window.end,
            service_name,
            metric_name,
            metric_type,
            unit,
            events,
        )
        yield json.dumps(result, allow_nan=False)


class _TraceWindowAggregator(ProcessWindowFunction):
    def open(self, runtime_context: RuntimeContext) -> None:  # noqa: ARG002
        pass

    def process(
        self,
        key: str,
        context: ProcessWindowFunction.Context,
        elements: Iterable[str],
    ) -> Iterable[str]:
        events = [json.loads(item) for item in elements]
        window = context.window()
        result = aggregate_traces(window.start, window.end, key, events)
        yield json.dumps(result, allow_nan=False)


def _process_record(
    raw_payload: str,
    source_topic: str,
    validator: Callable[[str, str], ValidationResult],
    transformer: Callable[[dict[str, Any], str], dict[str, Any]],
    metadata_map: dict[str, dict[str, str]],
) -> tuple[bool, str]:
    result = validator(raw_payload, source_topic)
    if not result.is_valid or result.parsed is None:
        dlq_record = build_dlq_record(result)
        return False, json.dumps(dlq_record, allow_nan=False)

    transformed = transformer(result.parsed, source_topic)
    enriched = enrich_event(transformed, metadata_map)
    return True, json.dumps(enriched, allow_nan=False)


def _configure_environment(
    env: StreamExecutionEnvironment, config: FlinkJobConfig
) -> None:
    env.set_parallelism(config.parallelism)
    env.enable_checkpointing(
        config.checkpoint_interval_ms,
        CheckpointingMode.AT_LEAST_ONCE,
    )
    checkpoint_cfg = env.get_checkpoint_config()
    checkpoint_cfg.set_checkpoint_storage_dir(config.checkpoint_dir)
    checkpoint_cfg.set_min_pause_between_checkpoints(2_000)
    checkpoint_cfg.set_checkpoint_timeout(30_000)


def _build_watermarks(config: FlinkJobConfig) -> WatermarkStrategy:
    # Call with_timestamp_assigner LAST: PyFlink's with_idleness() returns a new
    # WatermarkStrategy wrapper that drops any previously attached Python assigner.
    return (
        WatermarkStrategy.for_bounded_out_of_orderness(
            Duration.of_seconds(config.watermark_delay_seconds)
        )
        .with_idleness(Duration.of_seconds(config.watermark_idleness_seconds))
        .with_timestamp_assigner(_EventTimestampAssigner())
    )


def _wire_stream(
    env: StreamExecutionEnvironment,
    config: FlinkJobConfig,
    *,
    raw_topic: str,
    processed_topic: str,
    dlq_topic: str,
    group_suffix: str,
    validator: Callable[[str, str], ValidationResult],
    transformer: Callable[[dict[str, Any], str], dict[str, Any]],
    metadata_map: dict[str, dict[str, str]],
) -> Any:
    source = build_kafka_source(config, raw_topic, group_suffix)
    raw_stream = env.from_source(
        source,
        WatermarkStrategy.no_watermarks(),
        f"kafka-source-{group_suffix}",
    )

    tagged_stream = raw_stream.map(
        lambda payload: _process_record(
            payload,
            raw_topic,
            validator,
            transformer,
            metadata_map,
        ),
        output_type=Types.TUPLE([Types.BOOLEAN(), Types.STRING()]),
    ).name(f"validate-transform-enrich-{group_suffix}")

    valid_stream = (
        tagged_stream.filter(lambda item: item[0])
        .map(lambda item: item[1], output_type=Types.STRING())
        .name(f"valid-{group_suffix}")
    )

    dlq_stream = (
        tagged_stream.filter(lambda item: not item[0])
        .map(lambda item: item[1], output_type=Types.STRING())
        .name(f"dlq-{group_suffix}")
    )

    valid_stream.sink_to(build_kafka_sink(config, processed_topic)).name(
        f"kafka-sink-processed-{group_suffix}"
    )
    dlq_stream.sink_to(build_kafka_sink(config, dlq_topic)).name(
        f"kafka-sink-dlq-{group_suffix}"
    )
    return valid_stream


def build_and_execute_job(config: FlinkJobConfig | None = None) -> None:
    """Build the full StreamSight Flink topology and start continuous execution."""
    cfg = config if config is not None else load_flink_config()
    metadata_map = build_service_metadata_map(service_count=cfg.service_count)

    env = StreamExecutionEnvironment.get_execution_environment()
    _configure_environment(env, cfg)

    window_size = Time.seconds(cfg.window_size_seconds)
    allowed_lateness_ms = cfg.allowed_lateness_seconds * 1000
    watermarks = _build_watermarks(cfg)

    valid_logs = _wire_stream(
        env,
        cfg,
        raw_topic=cfg.raw_logs_topic,
        processed_topic=cfg.processed_logs_topic,
        dlq_topic=cfg.logs_dlq_topic,
        group_suffix="logs",
        validator=validate_log_json,
        transformer=transform_log,
        metadata_map=metadata_map,
    )
    valid_metrics = _wire_stream(
        env,
        cfg,
        raw_topic=cfg.raw_metrics_topic,
        processed_topic=cfg.processed_metrics_topic,
        dlq_topic=cfg.metrics_dlq_topic,
        group_suffix="metrics",
        validator=validate_metric_json,
        transformer=transform_metric,
        metadata_map=metadata_map,
    )
    valid_traces = _wire_stream(
        env,
        cfg,
        raw_topic=cfg.raw_traces_topic,
        processed_topic=cfg.processed_traces_topic,
        dlq_topic=cfg.traces_dlq_topic,
        group_suffix="traces",
        validator=validate_trace_json,
        transformer=transform_trace,
        metadata_map=metadata_map,
    )

    # Event-time tumbling window aggregations (1-minute default).
    log_aggs = (
        valid_logs.assign_timestamps_and_watermarks(watermarks)
        .key_by(lambda item: json.loads(item)["service_name"], key_type=Types.STRING())
        .window(TumblingEventTimeWindows.of(window_size))
        .allowed_lateness(allowed_lateness_ms)
        .process(_LogWindowAggregator(), output_type=Types.STRING())
        .name("aggregate-logs-1m")
    )
    log_aggs.sink_to(build_kafka_sink(cfg, cfg.log_aggregates_topic)).name(
        "kafka-sink-log-aggregates"
    )

    metric_aggs = (
        valid_metrics.assign_timestamps_and_watermarks(watermarks)
        .key_by(
            lambda item: (
                json.loads(item)["service_name"],
                json.loads(item)["metric_name"],
                json.loads(item)["metric_type"],
            ),
            key_type=Types.TUPLE([Types.STRING(), Types.STRING(), Types.STRING()]),
        )
        .window(TumblingEventTimeWindows.of(window_size))
        .allowed_lateness(allowed_lateness_ms)
        .process(_MetricWindowAggregator(), output_type=Types.STRING())
        .name("aggregate-metrics-1m")
    )
    metric_aggs.sink_to(build_kafka_sink(cfg, cfg.metric_aggregates_topic)).name(
        "kafka-sink-metric-aggregates"
    )

    trace_aggs = (
        valid_traces.assign_timestamps_and_watermarks(watermarks)
        .key_by(lambda item: json.loads(item)["service_name"], key_type=Types.STRING())
        .window(TumblingEventTimeWindows.of(window_size))
        .allowed_lateness(allowed_lateness_ms)
        .process(_TraceWindowAggregator(), output_type=Types.STRING())
        .name("aggregate-traces-1m")
    )
    trace_aggs.sink_to(build_kafka_sink(cfg, cfg.trace_aggregates_topic)).name(
        "kafka-sink-trace-aggregates"
    )

    logger.info(
        "Submitting StreamSight Flink job | kafka=%s | group=%s | offset_init=%s | "
        "window=%ds | allowed_lateness=%ds | checkpoint_interval=%dms",
        cfg.kafka_bootstrap_servers,
        cfg.consumer_group,
        cfg.offset_init,
        cfg.window_size_seconds,
        cfg.allowed_lateness_seconds,
        cfg.checkpoint_interval_ms,
    )
    env.execute("StreamSight-Telemetry-Processor")


if __name__ == "__main__":
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    )
    build_and_execute_job()

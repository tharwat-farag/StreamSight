"""ClickHouse database and table DDL definitions for StreamSight."""

from __future__ import annotations

from typing import Any

CLICKHOUSE_COLUMNS: dict[str, tuple[str, ...]] = {
    "logs": (
        "event_id",
        "timestamp",
        "service_name",
        "service_id",
        "environment",
        "region",
        "service_version",
        "enrichment_status",
        "level",
        "message",
        "trace_id",
        "span_id",
        "metadata_json",
        "processed_at",
        "processing_stage",
        "source_topic",
    ),
    "metrics": (
        "event_id",
        "timestamp",
        "service_name",
        "service_id",
        "environment",
        "region",
        "service_version",
        "enrichment_status",
        "metric_name",
        "metric_type",
        "metric_value",
        "unit",
        "labels_json",
        "processed_at",
        "processing_stage",
        "source_topic",
    ),
    "traces": (
        "event_id",
        "timestamp",
        "trace_id",
        "span_id",
        "parent_span_id",
        "service_name",
        "service_id",
        "environment",
        "region",
        "service_version",
        "enrichment_status",
        "operation_name",
        "duration_ms",
        "status",
        "attributes_json",
        "processed_at",
        "processing_stage",
        "source_topic",
    ),
    "log_aggregates": (
        "window_start",
        "window_end",
        "service_name",
        "total_count",
        "error_count",
        "counts_by_level_json",
    ),
    "metric_aggregates": (
        "window_start",
        "window_end",
        "service_name",
        "metric_name",
        "metric_type",
        "unit",
        "observation_count",
        "min_value",
        "max_value",
        "avg_value",
        "counter_delta",
    ),
    "trace_aggregates": (
        "window_start",
        "window_end",
        "service_name",
        "unique_trace_count",
        "span_count",
        "root_span_count",
        "error_span_count",
        "avg_span_duration_ms",
        "max_span_duration_ms",
        "aggregation_scope",
    ),
}


def build_table_ddls(database: str) -> dict[str, str]:
    """Return idempotent MergeTree DDL statements for all 6 StreamSight tables.

    Uses plain ``MergeTree`` rather than ``ReplacingMergeTree`` so duplicate
    deliveries under AT_LEAST_ONCE semantics are visible rather than silently hidden.
    """
    return {
        "logs": f"""
            CREATE TABLE IF NOT EXISTS {database}.logs (
                event_id String,
                timestamp DateTime64(6, 'UTC'),
                service_name LowCardinality(String),
                service_id LowCardinality(String),
                environment LowCardinality(String),
                region LowCardinality(String),
                service_version LowCardinality(String),
                enrichment_status LowCardinality(String),
                level LowCardinality(String),
                message String,
                trace_id Nullable(String),
                span_id Nullable(String),
                metadata_json String,
                processed_at DateTime64(6, 'UTC'),
                processing_stage LowCardinality(String),
                source_topic LowCardinality(String)
            )
            ENGINE = MergeTree
            PARTITION BY toYYYYMM(timestamp)
            ORDER BY (service_name, timestamp, event_id)
        """,
        "metrics": f"""
            CREATE TABLE IF NOT EXISTS {database}.metrics (
                event_id String,
                timestamp DateTime64(6, 'UTC'),
                service_name LowCardinality(String),
                service_id LowCardinality(String),
                environment LowCardinality(String),
                region LowCardinality(String),
                service_version LowCardinality(String),
                enrichment_status LowCardinality(String),
                metric_name LowCardinality(String),
                metric_type LowCardinality(String),
                metric_value Float64,
                unit LowCardinality(String),
                labels_json String,
                processed_at DateTime64(6, 'UTC'),
                processing_stage LowCardinality(String),
                source_topic LowCardinality(String)
            )
            ENGINE = MergeTree
            PARTITION BY toYYYYMM(timestamp)
            ORDER BY (service_name, metric_name, timestamp, event_id)
        """,
        "traces": f"""
            CREATE TABLE IF NOT EXISTS {database}.traces (
                event_id String,
                timestamp DateTime64(6, 'UTC'),
                trace_id String,
                span_id String,
                parent_span_id Nullable(String),
                service_name LowCardinality(String),
                service_id LowCardinality(String),
                environment LowCardinality(String),
                region LowCardinality(String),
                service_version LowCardinality(String),
                enrichment_status LowCardinality(String),
                operation_name LowCardinality(String),
                duration_ms Float64,
                status LowCardinality(String),
                attributes_json String,
                processed_at DateTime64(6, 'UTC'),
                processing_stage LowCardinality(String),
                source_topic LowCardinality(String)
            )
            ENGINE = MergeTree
            PARTITION BY toYYYYMM(timestamp)
            ORDER BY (service_name, timestamp, trace_id, span_id)
        """,
        "log_aggregates": f"""
            CREATE TABLE IF NOT EXISTS {database}.log_aggregates (
                window_start DateTime64(6, 'UTC'),
                window_end DateTime64(6, 'UTC'),
                service_name LowCardinality(String),
                total_count UInt64,
                error_count UInt64,
                counts_by_level_json String
            )
            ENGINE = MergeTree
            PARTITION BY toYYYYMM(window_start)
            ORDER BY (service_name, window_start, window_end)
        """,
        "metric_aggregates": f"""
            CREATE TABLE IF NOT EXISTS {database}.metric_aggregates (
                window_start DateTime64(6, 'UTC'),
                window_end DateTime64(6, 'UTC'),
                service_name LowCardinality(String),
                metric_name LowCardinality(String),
                metric_type LowCardinality(String),
                unit LowCardinality(String),
                observation_count UInt64,
                min_value Float64,
                max_value Float64,
                avg_value Nullable(Float64),
                counter_delta Nullable(Float64)
            )
            ENGINE = MergeTree
            PARTITION BY toYYYYMM(window_start)
            ORDER BY (service_name, metric_name, metric_type, window_start)
        """,
        "trace_aggregates": f"""
            CREATE TABLE IF NOT EXISTS {database}.trace_aggregates (
                window_start DateTime64(6, 'UTC'),
                window_end DateTime64(6, 'UTC'),
                service_name LowCardinality(String),
                unique_trace_count UInt64,
                span_count UInt64,
                root_span_count UInt64,
                error_span_count UInt64,
                avg_span_duration_ms Float64,
                max_span_duration_ms Float64,
                aggregation_scope LowCardinality(String)
            )
            ENGINE = MergeTree
            PARTITION BY toYYYYMM(window_start)
            ORDER BY (service_name, window_start, window_end)
        """,
    }


def ensure_clickhouse_schema(client: Any, database: str) -> None:
    """Create the ClickHouse database and all six analytical tables if absent."""
    client.command(f"CREATE DATABASE IF NOT EXISTS {database}")
    for ddl in build_table_ddls(database).values():
        client.command(ddl)

"""Apache Iceberg schemas, Arrow schemas, and daily event-time partitioning."""

from __future__ import annotations

from typing import Any

from pyiceberg.exceptions import NamespaceAlreadyExistsError, TableAlreadyExistsError
from pyiceberg.partitioning import PartitionField, PartitionSpec
from pyiceberg.schema import Schema
from pyiceberg.transforms import DayTransform
from pyiceberg.types import (
    DoubleType,
    LongType,
    NestedField,
    StringType,
    TimestamptzType,
)

ICEBERG_SCHEMAS: dict[str, Schema] = {
    "logs": Schema(
        NestedField(1, "event_id", StringType(), required=True),
        NestedField(2, "timestamp", TimestamptzType(), required=True),
        NestedField(3, "service_name", StringType(), required=True),
        NestedField(4, "service_id", StringType(), required=True),
        NestedField(5, "environment", StringType(), required=True),
        NestedField(6, "region", StringType(), required=True),
        NestedField(7, "service_version", StringType(), required=True),
        NestedField(8, "enrichment_status", StringType(), required=True),
        NestedField(9, "level", StringType(), required=True),
        NestedField(10, "message", StringType(), required=True),
        NestedField(11, "trace_id", StringType(), required=False),
        NestedField(12, "span_id", StringType(), required=False),
        NestedField(13, "metadata_json", StringType(), required=True),
        NestedField(14, "processed_at", TimestamptzType(), required=True),
        NestedField(15, "processing_stage", StringType(), required=True),
        NestedField(16, "source_topic", StringType(), required=True),
    ),
    "metrics": Schema(
        NestedField(1, "event_id", StringType(), required=True),
        NestedField(2, "timestamp", TimestamptzType(), required=True),
        NestedField(3, "service_name", StringType(), required=True),
        NestedField(4, "service_id", StringType(), required=True),
        NestedField(5, "environment", StringType(), required=True),
        NestedField(6, "region", StringType(), required=True),
        NestedField(7, "service_version", StringType(), required=True),
        NestedField(8, "enrichment_status", StringType(), required=True),
        NestedField(9, "metric_name", StringType(), required=True),
        NestedField(10, "metric_type", StringType(), required=True),
        NestedField(11, "metric_value", DoubleType(), required=True),
        NestedField(12, "unit", StringType(), required=True),
        NestedField(13, "labels_json", StringType(), required=True),
        NestedField(14, "processed_at", TimestamptzType(), required=True),
        NestedField(15, "processing_stage", StringType(), required=True),
        NestedField(16, "source_topic", StringType(), required=True),
    ),
    "traces": Schema(
        NestedField(1, "event_id", StringType(), required=True),
        NestedField(2, "timestamp", TimestamptzType(), required=True),
        NestedField(3, "trace_id", StringType(), required=True),
        NestedField(4, "span_id", StringType(), required=True),
        NestedField(5, "parent_span_id", StringType(), required=False),
        NestedField(6, "service_name", StringType(), required=True),
        NestedField(7, "service_id", StringType(), required=True),
        NestedField(8, "environment", StringType(), required=True),
        NestedField(9, "region", StringType(), required=True),
        NestedField(10, "service_version", StringType(), required=True),
        NestedField(11, "enrichment_status", StringType(), required=True),
        NestedField(12, "operation_name", StringType(), required=True),
        NestedField(13, "duration_ms", DoubleType(), required=True),
        NestedField(14, "status", StringType(), required=True),
        NestedField(15, "attributes_json", StringType(), required=True),
        NestedField(16, "processed_at", TimestamptzType(), required=True),
        NestedField(17, "processing_stage", StringType(), required=True),
        NestedField(18, "source_topic", StringType(), required=True),
    ),
    "log_aggregates": Schema(
        NestedField(1, "window_start", TimestamptzType(), required=True),
        NestedField(2, "window_end", TimestamptzType(), required=True),
        NestedField(3, "service_name", StringType(), required=True),
        NestedField(4, "total_count", LongType(), required=True),
        NestedField(5, "error_count", LongType(), required=True),
        NestedField(6, "counts_by_level_json", StringType(), required=True),
    ),
    "metric_aggregates": Schema(
        NestedField(1, "window_start", TimestamptzType(), required=True),
        NestedField(2, "window_end", TimestamptzType(), required=True),
        NestedField(3, "service_name", StringType(), required=True),
        NestedField(4, "metric_name", StringType(), required=True),
        NestedField(5, "metric_type", StringType(), required=True),
        NestedField(6, "unit", StringType(), required=True),
        NestedField(7, "observation_count", LongType(), required=True),
        NestedField(8, "min_value", DoubleType(), required=True),
        NestedField(9, "max_value", DoubleType(), required=True),
        NestedField(10, "avg_value", DoubleType(), required=False),
        NestedField(11, "counter_delta", DoubleType(), required=False),
    ),
    "trace_aggregates": Schema(
        NestedField(1, "window_start", TimestamptzType(), required=True),
        NestedField(2, "window_end", TimestamptzType(), required=True),
        NestedField(3, "service_name", StringType(), required=True),
        NestedField(4, "unique_trace_count", LongType(), required=True),
        NestedField(5, "span_count", LongType(), required=True),
        NestedField(6, "root_span_count", LongType(), required=True),
        NestedField(7, "error_span_count", LongType(), required=True),
        NestedField(8, "avg_span_duration_ms", DoubleType(), required=True),
        NestedField(9, "max_span_duration_ms", DoubleType(), required=True),
        NestedField(10, "aggregation_scope", StringType(), required=True),
    ),
}

# Partition by UTC day of event time (avoids high-cardinality partitions on service/trace_id).
PARTITION_SPECS: dict[str, PartitionSpec] = {
    "logs": PartitionSpec(
        PartitionField(source_id=2, field_id=1000, transform=DayTransform(), name="event_day")
    ),
    "metrics": PartitionSpec(
        PartitionField(source_id=2, field_id=1000, transform=DayTransform(), name="event_day")
    ),
    "traces": PartitionSpec(
        PartitionField(source_id=2, field_id=1000, transform=DayTransform(), name="event_day")
    ),
    "log_aggregates": PartitionSpec(
        PartitionField(source_id=1, field_id=1000, transform=DayTransform(), name="window_day")
    ),
    "metric_aggregates": PartitionSpec(
        PartitionField(source_id=1, field_id=1000, transform=DayTransform(), name="window_day")
    ),
    "trace_aggregates": PartitionSpec(
        PartitionField(source_id=1, field_id=1000, transform=DayTransform(), name="window_day")
    ),
}


def rows_to_arrow_table(stream_name: str, rows: list[dict[str, Any]]) -> Any:
    """Convert normalized stream rows into a PyArrow table matching Iceberg schema."""
    import pyarrow as pa

    schema = ICEBERG_SCHEMAS[stream_name]
    columns: dict[str, pa.Array] = {}
    for field in schema.fields:
        values = [row.get(field.name) for row in rows]
        if isinstance(field.field_type, TimestamptzType):
            arr = pa.array(values, type=pa.timestamp("us", tz="UTC"))
        elif isinstance(field.field_type, LongType):
            arr = pa.array(values, type=pa.int64())
        elif isinstance(field.field_type, DoubleType):
            arr = pa.array(values, type=pa.float64())
        else:
            arr = pa.array(values, type=pa.string())
        columns[field.name] = arr

    pa_fields = [
        pa.field(name, arr.type, nullable=not schema.find_field(name).required)
        for name, arr in columns.items()
    ]
    return pa.Table.from_arrays(list(columns.values()), schema=pa.schema(pa_fields))


def ensure_iceberg_tables(
    catalog: Any,
    namespace: str,
    warehouse: str,
) -> dict[str, Any]:
    """Ensure the namespace and all six Iceberg v2 Parquet tables exist."""
    try:
        catalog.create_namespace(namespace)
    except NamespaceAlreadyExistsError:
        pass

    tables: dict[str, Any] = {}
    base_warehouse = warehouse.rstrip("/")
    for name, schema in ICEBERG_SCHEMAS.items():
        identifier = f"{namespace}.{name}"
        location = f"{base_warehouse}/{name}"
        try:
            tables[name] = catalog.create_table(
                identifier=identifier,
                schema=schema,
                location=location,
                partition_spec=PARTITION_SPECS[name],
                properties={
                    "format-version": "2",
                    "write.format.default": "parquet",
                },
            )
        except TableAlreadyExistsError:
            tables[name] = catalog.load_table(identifier)
    return tables

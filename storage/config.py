"""Configuration management for StreamSight ClickHouse, MinIO, and Iceberg storage."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_ENV_PATH = PROJECT_ROOT / ".env"

STREAM_NAMES: tuple[str, ...] = (
    "logs",
    "metrics",
    "traces",
    "log_aggregates",
    "metric_aggregates",
    "trace_aggregates",
)


class StorageConfigError(ValueError):
    """Raised when required storage configuration is missing or invalid."""


@dataclass(frozen=True)
class StorageSettings:
    """Immutable settings for ClickHouse, MinIO, Iceberg, and storage ingestion."""

    # Kafka
    kafka_bootstrap_servers: str
    storage_consumer_group: str
    storage_offset_reset: str
    topic_processed_logs: str
    topic_processed_metrics: str
    topic_processed_traces: str
    topic_log_aggregates: str
    topic_metric_aggregates: str
    topic_trace_aggregates: str

    # ClickHouse
    clickhouse_host: str
    clickhouse_port: int
    clickhouse_native_port: int
    clickhouse_database: str
    clickhouse_user: str
    clickhouse_password: str

    # MinIO / S3
    minio_endpoint: str
    minio_root_user: str
    minio_root_password: str
    minio_bucket: str
    minio_region: str

    # Apache Iceberg (SQLite SqlCatalog + MinIO S3 warehouse)
    iceberg_catalog_name: str
    iceberg_namespace: str
    iceberg_catalog_uri: str
    iceberg_warehouse: str

    # Ingestion behavior
    storage_batch_size: int
    storage_flush_interval_seconds: float
    storage_max_retries: int
    storage_retry_backoff_seconds: float

    @property
    def topic_to_stream(self) -> dict[str, str]:
        """Map each consumed Kafka topic to its logical storage table name."""
        return {
            self.topic_processed_logs: "logs",
            self.topic_processed_metrics: "metrics",
            self.topic_processed_traces: "traces",
            self.topic_log_aggregates: "log_aggregates",
            self.topic_metric_aggregates: "metric_aggregates",
            self.topic_trace_aggregates: "trace_aggregates",
        }


def _require_non_empty(name: str, value: str | None) -> str:
    if value is None or not value.strip():
        raise StorageConfigError(
            f"Missing or empty required configuration variable: {name}"
        )
    return value.strip()


def _optional_non_empty(name: str, value: str | None, default: str) -> str:
    if value is None or not value.strip():
        return default
    return value.strip()


def _require_positive_int(name: str, value: str | None, default: int) -> int:
    raw = default if (value is None or not value.strip()) else value.strip()
    try:
        parsed = int(raw)
    except ValueError as exc:
        raise StorageConfigError(
            f"Configuration variable {name} must be a valid integer, got {raw!r}"
        ) from exc
    if parsed <= 0:
        raise StorageConfigError(
            f"Configuration variable {name} must be a positive integer (> 0), got {parsed}"
        )
    return parsed


def _require_positive_float(name: str, value: str | None, default: float) -> float:
    raw = default if (value is None or not value.strip()) else value.strip()
    try:
        parsed = float(raw)
    except ValueError as exc:
        raise StorageConfigError(
            f"Configuration variable {name} must be a valid number, got {raw!r}"
        ) from exc
    if parsed <= 0:
        raise StorageConfigError(
            f"Configuration variable {name} must be > 0, got {parsed}"
        )
    return parsed


def load_storage_settings(
    env_path: Path | str | None = None,
    *,
    override: bool = False,
    use_dotenv: bool = True,
) -> StorageSettings:
    """Load and validate Day 4 storage settings from environment variables."""
    if use_dotenv:
        if env_path is not None:
            resolved = Path(env_path)
            if not resolved.is_file():
                raise StorageConfigError(f"Environment file not found: {resolved}")
            load_dotenv(dotenv_path=resolved, override=override)
        elif DEFAULT_ENV_PATH.is_file():
            load_dotenv(dotenv_path=DEFAULT_ENV_PATH, override=override)

    offset_reset = _optional_non_empty(
        "STORAGE_OFFSET_RESET", os.getenv("STORAGE_OFFSET_RESET"), "earliest"
    ).lower()
    if offset_reset not in ("earliest", "latest"):
        raise StorageConfigError(
            f"STORAGE_OFFSET_RESET must be 'earliest' or 'latest', got {offset_reset!r}"
        )

    minio_bucket = _optional_non_empty(
        "MINIO_BUCKET", os.getenv("MINIO_BUCKET"), "streamsight-lakehouse"
    )
    default_catalog_path = (PROJECT_ROOT / "storage" / "iceberg" / "catalog.db").as_posix()

    settings = StorageSettings(
        kafka_bootstrap_servers=_require_non_empty(
            "KAFKA_BOOTSTRAP_SERVERS", os.getenv("KAFKA_BOOTSTRAP_SERVERS")
        ),
        storage_consumer_group=_optional_non_empty(
            "STORAGE_CONSUMER_GROUP",
            os.getenv("STORAGE_CONSUMER_GROUP"),
            "streamsight-storage-v1",
        ),
        storage_offset_reset=offset_reset,
        topic_processed_logs=_optional_non_empty(
            "KAFKA_TOPIC_PROCESSED_LOGS",
            os.getenv("KAFKA_TOPIC_PROCESSED_LOGS"),
            "processed.logs",
        ),
        topic_processed_metrics=_optional_non_empty(
            "KAFKA_TOPIC_PROCESSED_METRICS",
            os.getenv("KAFKA_TOPIC_PROCESSED_METRICS"),
            "processed.metrics",
        ),
        topic_processed_traces=_optional_non_empty(
            "KAFKA_TOPIC_PROCESSED_TRACES",
            os.getenv("KAFKA_TOPIC_PROCESSED_TRACES"),
            "processed.traces",
        ),
        topic_log_aggregates=_optional_non_empty(
            "KAFKA_TOPIC_LOG_AGGREGATES",
            os.getenv("KAFKA_TOPIC_LOG_AGGREGATES"),
            "analytics.log_aggregates",
        ),
        topic_metric_aggregates=_optional_non_empty(
            "KAFKA_TOPIC_METRIC_AGGREGATES",
            os.getenv("KAFKA_TOPIC_METRIC_AGGREGATES"),
            "analytics.metric_aggregates",
        ),
        topic_trace_aggregates=_optional_non_empty(
            "KAFKA_TOPIC_TRACE_AGGREGATES",
            os.getenv("KAFKA_TOPIC_TRACE_AGGREGATES"),
            "analytics.trace_aggregates",
        ),
        clickhouse_host=_optional_non_empty(
            "CLICKHOUSE_HOST", os.getenv("CLICKHOUSE_HOST"), "localhost"
        ),
        clickhouse_port=_require_positive_int(
            "CLICKHOUSE_PORT", os.getenv("CLICKHOUSE_PORT"), 8123
        ),
        clickhouse_native_port=_require_positive_int(
            "CLICKHOUSE_NATIVE_PORT", os.getenv("CLICKHOUSE_NATIVE_PORT"), 9000
        ),
        clickhouse_database=_optional_non_empty(
            "CLICKHOUSE_DATABASE", os.getenv("CLICKHOUSE_DATABASE"), "streamsight"
        ),
        clickhouse_user=_require_non_empty(
            "CLICKHOUSE_USER", os.getenv("CLICKHOUSE_USER")
        ),
        clickhouse_password=_require_non_empty(
            "CLICKHOUSE_PASSWORD", os.getenv("CLICKHOUSE_PASSWORD")
        ),
        minio_endpoint=_optional_non_empty(
            "MINIO_ENDPOINT", os.getenv("MINIO_ENDPOINT"), "http://localhost:9002"
        ),
        minio_root_user=_require_non_empty(
            "MINIO_ROOT_USER", os.getenv("MINIO_ROOT_USER")
        ),
        minio_root_password=_require_non_empty(
            "MINIO_ROOT_PASSWORD", os.getenv("MINIO_ROOT_PASSWORD")
        ),
        minio_bucket=minio_bucket,
        minio_region=_optional_non_empty(
            "MINIO_REGION", os.getenv("MINIO_REGION"), "us-east-1"
        ),
        iceberg_catalog_name=_optional_non_empty(
            "ICEBERG_CATALOG_NAME", os.getenv("ICEBERG_CATALOG_NAME"), "streamsight"
        ),
        iceberg_namespace=_optional_non_empty(
            "ICEBERG_NAMESPACE", os.getenv("ICEBERG_NAMESPACE"), "streamsight"
        ),
        iceberg_catalog_uri=_optional_non_empty(
            "ICEBERG_CATALOG_URI",
            os.getenv("ICEBERG_CATALOG_URI"),
            f"sqlite:///{default_catalog_path}",
        ),
        iceberg_warehouse=_optional_non_empty(
            "ICEBERG_WAREHOUSE",
            os.getenv("ICEBERG_WAREHOUSE"),
            f"s3://{minio_bucket}/warehouse",
        ),
        storage_batch_size=_require_positive_int(
            "STORAGE_BATCH_SIZE", os.getenv("STORAGE_BATCH_SIZE"), 50
        ),
        storage_flush_interval_seconds=_require_positive_float(
            "STORAGE_FLUSH_INTERVAL_SECONDS",
            os.getenv("STORAGE_FLUSH_INTERVAL_SECONDS"),
            5.0,
        ),
        storage_max_retries=_require_positive_int(
            "STORAGE_MAX_RETRIES", os.getenv("STORAGE_MAX_RETRIES"), 3
        ),
        storage_retry_backoff_seconds=_require_positive_float(
            "STORAGE_RETRY_BACKOFF_SECONDS",
            os.getenv("STORAGE_RETRY_BACKOFF_SECONDS"),
            1.0,
        ),
    )

    topics = list(settings.topic_to_stream.keys())
    if len(set(topics)) != len(topics):
        raise StorageConfigError("All configured storage Kafka topics must be distinct")

    return settings

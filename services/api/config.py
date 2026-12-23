"""Environment-based configuration for the StreamSight FastAPI backend."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parents[2]


def _parse_int(name: str, default: int, *, min_value: int = 1, max_value: int | None = None) -> int:
    raw = os.getenv(name)
    value = default if raw is None or raw.strip() == "" else None
    if value is None:
        try:
            value = int(raw.strip())  # type: ignore[union-attr]
        except ValueError as exc:
            raise ValueError(f"Invalid integer for {name}: {raw!r}") from exc
    if value < min_value or (max_value is not None and value > max_value):
        bound = f">= {min_value}" if max_value is None else f"between {min_value} and {max_value}"
        raise ValueError(f"{name} must be {bound}, got {value}")
    return value


def _parse_bool(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None or raw.strip() == "":
        return default
    lowered = raw.strip().lower()
    if lowered in {"1", "true", "yes", "on"}:
        return True
    if lowered in {"0", "false", "no", "off"}:
        return False
    raise ValueError(f"Invalid boolean for {name}: {raw!r}")


def _parse_origins(raw: str | None) -> tuple[str, ...]:
    if not raw or not raw.strip():
        return ("http://localhost:3000", "http://127.0.0.1:3000")
    return tuple(origin.strip().rstrip("/") for origin in raw.split(",") if origin.strip())


@dataclass(frozen=True)
class ApiSettings:
    """Immutable configuration for the StreamSight data serving API."""

    api_env: str
    api_host: str
    api_port: int
    api_cors_origins: tuple[str, ...]
    api_rate_limit_per_minute: int
    api_query_timeout_seconds: int
    api_log_level: str

    data_source_mode: str
    demo_data_dir: str

    clickhouse_host: str
    clickhouse_port: int
    clickhouse_database: str
    clickhouse_user: str
    clickhouse_password: str
    clickhouse_secure: bool

    kafka_bootstrap_servers: str | None
    schema_registry_url: str | None
    flink_jobmanager_url: str | None
    minio_health_url: str | None
    airflow_health_url: str | None
    storage_ingestor_status_mode: str


def load_api_settings(*, use_dotenv: bool = True) -> ApiSettings:
    """Load and validate API configuration from environment variables."""
    if use_dotenv:
        env_path = PROJECT_ROOT / ".env"
        if env_path.is_file():
            load_dotenv(env_path, override=False)

    data_source_mode = os.getenv("DATA_SOURCE_MODE", "clickhouse").strip().lower()
    if data_source_mode not in {"clickhouse", "demo"}:
        raise ValueError(
            f"DATA_SOURCE_MODE must be 'clickhouse' or 'demo', got {data_source_mode!r}"
        )

    default_demo_dir = str(Path(__file__).resolve().parent / "demo_data")
    demo_data_dir = os.getenv("DEMO_DATA_DIR", default_demo_dir).strip() or default_demo_dir

    ch_host = os.getenv("CLICKHOUSE_HOST", "localhost").strip()
    if data_source_mode == "clickhouse" and not ch_host:
        raise ValueError("CLICKHOUSE_HOST must not be empty")

    ch_database = os.getenv("CLICKHOUSE_DATABASE", "streamsight").strip()
    if not ch_database or not ch_database.replace("_", "").isalnum():
        raise ValueError(f"Invalid CLICKHOUSE_DATABASE identifier: {ch_database!r}")

    ch_user = os.getenv("CLICKHOUSE_USER", "streamsight").strip()
    if data_source_mode == "clickhouse" and not ch_user:
        raise ValueError("CLICKHOUSE_USER must not be empty")

    ch_password = os.getenv("CLICKHOUSE_PASSWORD", "")

    return ApiSettings(
        api_env=os.getenv("API_ENV", "development").strip().lower(),
        api_host=os.getenv("API_HOST", "0.0.0.0").strip(),
        api_port=_parse_int("API_PORT", 8000, min_value=1, max_value=65535),
        api_cors_origins=_parse_origins(os.getenv("API_CORS_ORIGINS")),
        api_rate_limit_per_minute=_parse_int("API_RATE_LIMIT_PER_MINUTE", 180, min_value=10, max_value=10000),
        api_query_timeout_seconds=_parse_int("API_QUERY_TIMEOUT_SECONDS", 15, min_value=1, max_value=120),
        api_log_level=os.getenv("API_LOG_LEVEL", "INFO").strip().upper(),
        data_source_mode=data_source_mode,
        demo_data_dir=demo_data_dir,
        clickhouse_host=ch_host,
        clickhouse_port=_parse_int("CLICKHOUSE_PORT", 8123, min_value=1, max_value=65535),
        clickhouse_database=ch_database,
        clickhouse_user=ch_user,
        clickhouse_password=ch_password,
        clickhouse_secure=_parse_bool("CLICKHOUSE_SECURE", False),
        kafka_bootstrap_servers=(os.getenv("KAFKA_BOOTSTRAP_SERVERS") or "").strip() or None,
        schema_registry_url=(os.getenv("SCHEMA_REGISTRY_URL") or "").strip().rstrip("/") or None,
        flink_jobmanager_url=(os.getenv("FLINK_JOBMANAGER_URL") or "").strip().rstrip("/") or None,
        minio_health_url=(os.getenv("MINIO_HEALTH_URL") or "").strip() or None,
        airflow_health_url=(os.getenv("AIRFLOW_HEALTH_URL") or "").strip() or None,
        storage_ingestor_status_mode=os.getenv("STORAGE_INGESTOR_STATUS_MODE", "clickhouse_freshness").strip(),
    )

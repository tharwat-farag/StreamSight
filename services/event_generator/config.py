"""Configuration management for the StreamSight event generator."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_ENV_PATH = PROJECT_ROOT / ".env"


class ConfigurationError(ValueError):
    """Raised when required configuration is missing or invalid."""


@dataclass(frozen=True)
class Settings:
    """Immutable runtime settings loaded from environment variables."""

    kafka_bootstrap_servers: str
    kafka_topic_logs: str
    kafka_topic_metrics: str
    kafka_topic_traces: str
    service_count: int
    events_per_second: int


def _require_non_empty(name: str, value: str | None) -> str:
    if value is None or not value.strip():
        raise ConfigurationError(
            f"Missing or empty required configuration variable: {name}"
        )
    return value.strip()


def _require_positive_int(name: str, value: str | None) -> int:
    raw = _require_non_empty(name, value)
    try:
        parsed = int(raw)
    except ValueError as exc:
        raise ConfigurationError(
            f"Configuration variable {name} must be a valid integer, got {raw!r}"
        ) from exc

    if parsed <= 0:
        raise ConfigurationError(
            f"Configuration variable {name} must be a positive integer (> 0), got {parsed}"
        )
    return parsed


def load_settings(
    env_path: Path | str | None = None,
    *,
    override: bool = False,
    use_dotenv: bool = True,
) -> Settings:
    """Load and validate StreamSight event generator settings.

    Args:
        env_path: Optional explicit path to a ``.env`` file. Defaults to the
            ``.env`` file in the project root.
        override: Whether values from the ``.env`` file override already set
            environment variables.
        use_dotenv: When False, skip reading any ``.env`` file and read only
            from ``os.environ`` (useful for isolated tests or container runs).

    Raises:
        ConfigurationError: If a required setting is missing or invalid.
    """
    if use_dotenv:
        if env_path is not None:
            resolved_env = Path(env_path)
            if not resolved_env.is_file():
                raise ConfigurationError(
                    f"Environment file not found: {resolved_env}"
                )
            load_dotenv(dotenv_path=resolved_env, override=override)
        elif DEFAULT_ENV_PATH.is_file():
            load_dotenv(dotenv_path=DEFAULT_ENV_PATH, override=override)

    return Settings(
        kafka_bootstrap_servers=_require_non_empty(
            "KAFKA_BOOTSTRAP_SERVERS", os.getenv("KAFKA_BOOTSTRAP_SERVERS")
        ),
        kafka_topic_logs=_require_non_empty(
            "KAFKA_TOPIC_LOGS", os.getenv("KAFKA_TOPIC_LOGS")
        ),
        kafka_topic_metrics=_require_non_empty(
            "KAFKA_TOPIC_METRICS", os.getenv("KAFKA_TOPIC_METRICS")
        ),
        kafka_topic_traces=_require_non_empty(
            "KAFKA_TOPIC_TRACES", os.getenv("KAFKA_TOPIC_TRACES")
        ),
        service_count=_require_positive_int(
            "SERVICE_COUNT", os.getenv("SERVICE_COUNT")
        ),
        events_per_second=_require_positive_int(
            "EVENTS_PER_SECOND", os.getenv("EVENTS_PER_SECOND")
        ),
    )

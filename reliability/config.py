"""Configuration for StreamSight Day 5 reliability and data quality modules."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class ReliabilitySettings:
    """Immutable settings controlling retry, backoff, replay, and idempotency."""

    max_retries: int = 4
    initial_backoff_seconds: float = 0.5
    max_backoff_seconds: float = 10.0
    jitter_ratio: float = 0.2
    max_replay_attempts: int = 3
    replay_consumer_group: str = "streamsight-replay-v1"
    idempotency_db_path: Path = Path("storage/iceberg/idempotency.db")

    def __post_init__(self) -> None:
        if self.max_retries <= 0:
            raise ValueError("max_retries must be > 0")
        if self.initial_backoff_seconds <= 0:
            raise ValueError("initial_backoff_seconds must be > 0")
        if self.max_backoff_seconds < self.initial_backoff_seconds:
            raise ValueError("max_backoff_seconds must be >= initial_backoff_seconds")
        if not 0.0 <= self.jitter_ratio <= 1.0:
            raise ValueError("jitter_ratio must be between 0.0 and 1.0")
        if self.max_replay_attempts <= 0:
            raise ValueError("max_replay_attempts must be > 0")


def load_reliability_settings() -> ReliabilitySettings:
    """Load reliability settings from environment variables with safe defaults."""
    return ReliabilitySettings(
        max_retries=int(os.getenv("RELIABILITY_MAX_RETRIES", "4")),
        initial_backoff_seconds=float(os.getenv("RELIABILITY_INITIAL_BACKOFF_SECONDS", "0.5")),
        max_backoff_seconds=float(os.getenv("RELIABILITY_MAX_BACKOFF_SECONDS", "10.0")),
        jitter_ratio=float(os.getenv("RELIABILITY_JITTER_RATIO", "0.2")),
        max_replay_attempts=int(os.getenv("RELIABILITY_MAX_REPLAY_ATTEMPTS", "3")),
        replay_consumer_group=os.getenv("RELIABILITY_REPLAY_GROUP", "streamsight-replay-v1"),
        idempotency_db_path=Path(
            os.getenv("RELIABILITY_IDEMPOTENCY_DB", "storage/iceberg/idempotency.db")
        ),
    )

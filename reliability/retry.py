"""Retry and exponential backoff policy distinguishing transient vs permanent errors."""

from __future__ import annotations

import logging
import random
import sqlite3
import time
from dataclasses import dataclass
from typing import Callable, TypeVar

from reliability.metrics import ReliabilityMetrics

logger = logging.getLogger(__name__)
T = TypeVar("T")

PERMANENT_ERROR_TYPES: tuple[type[BaseException], ...] = (
    ValueError,
    TypeError,
    KeyError,
)


def is_transient_error(exc: BaseException) -> bool:
    """Classify an exception as transient (retryable) or permanent (non-retryable)."""
    if isinstance(exc, PERMANENT_ERROR_TYPES):
        return False
    if isinstance(exc, sqlite3.OperationalError):
        return "locked" in str(exc).lower() or "busy" in str(exc).lower()
    if isinstance(exc, (TimeoutError, ConnectionError, OSError, RuntimeError)):
        return True
    # Unknown runtime/network/driver errors default to transient with bounded retries.
    return True


@dataclass(frozen=True)
class RetryPolicy:
    """Bounded exponential backoff policy with capped delay and optional jitter."""

    max_attempts: int = 4
    initial_backoff_seconds: float = 0.5
    max_backoff_seconds: float = 10.0
    jitter_ratio: float = 0.2

    def compute_delay(self, attempt: int, rng: random.Random | None = None) -> float:
        """Compute delay in seconds after the given 1-indexed failed ``attempt``."""
        exp_delay = self.initial_backoff_seconds * (2 ** max(0, attempt - 1))
        capped = min(self.max_backoff_seconds, exp_delay)
        if self.jitter_ratio <= 0.0:
            return capped
        generator = rng if rng is not None else random
        jitter_span = capped * self.jitter_ratio
        return max(0.0, capped + generator.uniform(-jitter_span, jitter_span))

    def execute(
        self,
        operation_name: str,
        fn: Callable[[], T],
        *,
        metrics: ReliabilityMetrics | None = None,
        classifier: Callable[[BaseException], bool] = is_transient_error,
        sleep_fn: Callable[[float], None] = time.sleep,
        rng: random.Random | None = None,
    ) -> T:
        """Execute ``fn`` with bounded retries on transient errors only."""
        last_exc: BaseException | None = None
        for attempt in range(1, self.max_attempts + 1):
            try:
                return fn()
            except BaseException as exc:
                last_exc = exc
                if not classifier(exc):
                    if metrics is not None:
                        metrics.retry_failures_total += 1
                    logger.error(
                        "Permanent error in %s (attempt %d/%d): %s; aborting without retry",
                        operation_name,
                        attempt,
                        self.max_attempts,
                        exc,
                    )
                    raise

                if attempt < self.max_attempts:
                    if metrics is not None:
                        metrics.retry_attempts_total += 1
                    delay = self.compute_delay(attempt, rng=rng)
                    logger.warning(
                        "Transient error in %s (attempt %d/%d): %s; retrying in %.3fs",
                        operation_name,
                        attempt,
                        self.max_attempts,
                        exc,
                        delay,
                    )
                    sleep_fn(delay)
                else:
                    if metrics is not None:
                        metrics.retry_failures_total += 1
                    logger.error(
                        "Exhausted retries for %s after %d attempts: %s",
                        operation_name,
                        self.max_attempts,
                        exc,
                    )

        assert last_exc is not None
        raise last_exc

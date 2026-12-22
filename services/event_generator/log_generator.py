"""Realistic application log event generator for StreamSight."""

from __future__ import annotations

import random
import uuid
from datetime import datetime, timezone
from typing import Any

from services.event_generator.service_registry import ServiceRegistry, SimulatedService
from streaming.schemas.log_schema import LogEvent

_LEVEL_WEIGHTS: tuple[tuple[str, int], ...] = (
    ("DEBUG", 10),
    ("INFO", 68),
    ("WARNING", 14),
    ("ERROR", 6),
    ("CRITICAL", 2),
)

_HTTP_METHODS: tuple[str, ...] = ("GET", "POST", "PUT", "DELETE")
_ENDPOINTS: tuple[str, ...] = (
    "/api/v1/orders",
    "/api/v1/payments",
    "/api/v1/users/profile",
    "/api/v1/inventory/stock",
    "/api/v1/auth/token",
    "/api/v1/search",
    "/health/ready",
)
_CACHE_KEYS: tuple[str, ...] = (
    "user:profile",
    "catalog:featured",
    "session:active",
    "pricing:tier",
)


class LogGenerator:
    """Generates structured application log events across simulated services."""

    def __init__(self, registry: ServiceRegistry, seed: int | None = None) -> None:
        self._registry = registry
        self._rng = random.Random(seed)
        self._levels = [item[0] for item in _LEVEL_WEIGHTS]
        self._weights = [item[1] for item in _LEVEL_WEIGHTS]

    def _random_hex(self, num_bits: int) -> str:
        width = num_bits // 4
        return f"{self._rng.getrandbits(num_bits):0{width}x}"

    def _build_scenario(self, level: str) -> tuple[str, dict[str, Any]]:
        endpoint = self._rng.choice(_ENDPOINTS)
        method = self._rng.choice(_HTTP_METHODS)

        if level == "DEBUG":
            cache_key = self._rng.choice(_CACHE_KEYS)
            scenarios = (
                (
                    f"Cache hit for key '{cache_key}'",
                    {"scenario": "cache_hit", "cache_key": cache_key, "ttl_sec": 120},
                ),
                (
                    f"Cache miss for key '{cache_key}'; loading from primary database",
                    {"scenario": "cache_miss", "cache_key": cache_key},
                ),
                (
                    "Executed database query on read replica",
                    {
                        "scenario": "db_query",
                        "db_operation": "SELECT",
                        "rows_returned": self._rng.randint(0, 250),
                        "duration_ms": round(self._rng.uniform(1.5, 45.0), 2),
                    },
                ),
            )
            return self._rng.choice(scenarios)

        if level == "INFO":
            latency = round(self._rng.uniform(8.0, 180.0), 2)
            scenarios = (
                (
                    f"{method} {endpoint} completed with status 200",
                    {
                        "scenario": "api_request",
                        "http_method": method,
                        "endpoint": endpoint,
                        "status_code": 200,
                        "duration_ms": latency,
                    },
                ),
                (
                    "Service health check passed",
                    {"scenario": "health_check", "endpoint": "/health/ready", "status": "UP"},
                ),
                (
                    "Database query completed successfully",
                    {
                        "scenario": "db_query",
                        "db_operation": self._rng.choice(("SELECT", "INSERT", "UPDATE")),
                        "duration_ms": round(self._rng.uniform(2.0, 60.0), 2),
                    },
                ),
                (
                    f"Cache hit ratio steady for '{self._rng.choice(_CACHE_KEYS)}'",
                    {
                        "scenario": "cache_hit",
                        "hit_rate_percent": round(self._rng.uniform(82.0, 98.5), 2),
                    },
                ),
            )
            return self._rng.choice(scenarios)

        if level == "WARNING":
            scenarios = (
                (
                    f"Slow response detected for {method} {endpoint}",
                    {
                        "scenario": "timeout_warning",
                        "http_method": method,
                        "endpoint": endpoint,
                        "duration_ms": round(self._rng.uniform(600.0, 2200.0), 2),
                    },
                ),
                (
                    "Authentication token nearing expiration; retry requested",
                    {"scenario": "auth_warning", "status_code": 401},
                ),
                (
                    f"Cache miss spike detected for '{self._rng.choice(_CACHE_KEYS)}'",
                    {"scenario": "cache_miss", "retry_attempt": self._rng.randint(1, 3)},
                ),
            )
            return self._rng.choice(scenarios)

        if level == "ERROR":
            scenarios = (
                (
                    f"Authentication failure on {endpoint}: invalid credentials",
                    {
                        "scenario": "auth_failure",
                        "endpoint": endpoint,
                        "status_code": 401,
                        "error_code": "AUTH_INVALID_TOKEN",
                    },
                ),
                (
                    "Payment processing failed: upstream gateway declined transaction",
                    {
                        "scenario": "payment_failure",
                        "status_code": 502,
                        "error_code": "PAYMENT_GATEWAY_DECLINED",
                        "retryable": True,
                    },
                ),
                (
                    f"Upstream timeout waiting for response on {method} {endpoint}",
                    {
                        "scenario": "timeout",
                        "http_method": method,
                        "endpoint": endpoint,
                        "status_code": 504,
                        "timeout_ms": self._rng.choice((3000, 5000)),
                    },
                ),
            )
            return self._rng.choice(scenarios)

        # CRITICAL
        scenarios = (
            (
                "Payment processing circuit breaker opened after repeated failures",
                {
                    "scenario": "payment_failure",
                    "error_code": "PAYMENT_CIRCUIT_OPEN",
                    "consecutive_failures": self._rng.randint(5, 20),
                },
            ),
            (
                "Database connection pool exhausted; requests timing out",
                {
                    "scenario": "timeout",
                    "error_code": "DB_POOL_EXHAUSTED",
                    "pool_size": 50,
                },
            ),
        )
        return self._rng.choice(scenarios)

    def generate(self, service: SimulatedService | None = None) -> LogEvent:
        """Generate a single realistic structured LogEvent."""
        svc = service if service is not None else self._registry.get_random_service()
        level = self._rng.choices(self._levels, weights=self._weights, k=1)[0]
        message, scenario_metadata = self._build_scenario(level)

        metadata: dict[str, Any] = {
            "service_id": svc.service_id,
            "region": svc.region,
            "version": svc.version,
            **scenario_metadata,
        }

        return LogEvent(
            event_id=str(uuid.uuid4()),
            timestamp=datetime.now(timezone.utc),
            service_name=svc.service_name,
            level=level,
            message=message,
            environment=svc.environment,
            trace_id=self._random_hex(128),
            span_id=self._random_hex(64),
            metadata=metadata,
        )

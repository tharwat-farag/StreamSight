"""Simulated microservice registry for StreamSight event generation."""

from __future__ import annotations

import random
from dataclasses import dataclass

PREDEFINED_SERVICE_NAMES: tuple[str, ...] = (
    "api-gateway",
    "auth-service",
    "user-service",
    "payment-service",
    "order-service",
    "inventory-service",
    "notification-service",
    "product-service",
    "search-service",
    "shipping-service",
    "recommendation-service",
    "analytics-service",
    "billing-service",
    "cart-service",
    "catalog-service",
    "checkout-service",
    "config-service",
    "coupon-service",
    "currency-service",
    "customer-support-service",
    "email-service",
    "feature-flag-service",
    "fraud-detection-service",
    "fulfillment-service",
    "geo-location-service",
    "identity-service",
    "image-processing-service",
    "invoice-service",
    "loyalty-service",
    "media-service",
    "metrics-collector",
    "notification-worker",
    "order-history-service",
    "pricing-service",
    "profile-service",
    "promotion-service",
    "push-gateway",
    "rate-limiter-service",
    "refund-service",
    "reporting-service",
    "review-service",
    "risk-engine",
    "scheduler-service",
    "session-service",
    "sms-service",
    "subscription-service",
    "tax-service",
    "tracking-service",
    "warehouse-service",
    "webhook-dispatcher",
)

ENVIRONMENTS: tuple[str, ...] = ("production", "staging")
REGIONS: tuple[str, ...] = ("us-east-1", "us-west-2", "eu-west-1", "ap-southeast-1")
VERSIONS: tuple[str, ...] = ("1.0.0", "1.2.1", "1.4.0", "2.0.3", "2.1.5", "2.3.0")


@dataclass(frozen=True)
class SimulatedService:
    """Metadata describing a single simulated microservice."""

    service_name: str
    service_id: str
    environment: str
    region: str
    version: str


class ServiceRegistry:
    """Maintains a deterministic catalog of simulated microservices."""

    def __init__(self, service_count: int = 50, seed: int | None = None) -> None:
        if isinstance(service_count, bool) or not isinstance(service_count, int):
            raise ValueError("service_count must be an integer")
        if service_count <= 0:
            raise ValueError(f"service_count must be > 0, got {service_count}")

        self._rng = random.Random(seed)
        self._services: tuple[SimulatedService, ...] = self._build_services(
            service_count
        )
        self._by_name: dict[str, SimulatedService] = {
            service.service_name: service for service in self._services
        }
        self._service_names: frozenset[str] = frozenset(self._by_name.keys())

    @staticmethod
    def _generate_service_name(index: int, used_names: set[str]) -> str:
        if index < len(PREDEFINED_SERVICE_NAMES):
            candidate = PREDEFINED_SERVICE_NAMES[index]
            if candidate not in used_names:
                return candidate
        counter = index + 1
        while True:
            candidate = f"microservice-{counter:03d}"
            if candidate not in used_names:
                return candidate
            counter += 1

    def _build_services(self, service_count: int) -> tuple[SimulatedService, ...]:
        services: list[SimulatedService] = []
        used_names: set[str] = set()
        for idx in range(service_count):
            name = self._generate_service_name(idx, used_names)
            used_names.add(name)
            service_id = f"svc-{idx + 1:03d}"
            # Deterministic metadata distribution derived from index.
            environment = "production" if idx % 5 != 4 else "staging"
            region = REGIONS[idx % len(REGIONS)]
            version = VERSIONS[idx % len(VERSIONS)]
            services.append(
                SimulatedService(
                    service_name=name,
                    service_id=service_id,
                    environment=environment,
                    region=region,
                    version=version,
                )
            )
        return tuple(services)

    @property
    def service_count(self) -> int:
        """Return the total number of registered simulated services."""
        return len(self._services)

    @property
    def service_names(self) -> frozenset[str]:
        """Return the set of all registered service names."""
        return self._service_names

    def get_all_services(self) -> tuple[SimulatedService, ...]:
        """Return all registered simulated services."""
        return self._services

    def get_service(self, service_name: str) -> SimulatedService:
        """Look up a simulated service by name."""
        if service_name not in self._by_name:
            raise KeyError(f"Unknown service name: {service_name}")
        return self._by_name[service_name]

    def get_random_service(self) -> SimulatedService:
        """Select a simulated service randomly."""
        return self._rng.choice(self._services)

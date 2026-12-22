"""Realistic distributed trace generator for StreamSight."""

from __future__ import annotations

import random
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any

from services.event_generator.service_registry import ServiceRegistry, SimulatedService
from streaming.schemas.trace_schema import TraceEvent


@dataclass(frozen=True)
class _SpanNode:
    service_name: str
    operation_name: str
    children: tuple[_SpanNode, ...] = ()


_TRACE_TEMPLATES: tuple[_SpanNode, ...] = (
    _SpanNode(
        service_name="api-gateway",
        operation_name="POST /api/v1/orders",
        children=(
            _SpanNode(service_name="auth-service", operation_name="verify_jwt"),
            _SpanNode(
                service_name="order-service",
                operation_name="create_order",
                children=(
                    _SpanNode(
                        service_name="payment-service",
                        operation_name="charge_customer",
                    ),
                    _SpanNode(
                        service_name="inventory-service",
                        operation_name="reserve_stock",
                    ),
                ),
            ),
        ),
    ),
    _SpanNode(
        service_name="api-gateway",
        operation_name="GET /api/v1/search",
        children=(
            _SpanNode(service_name="auth-service", operation_name="validate_session"),
            _SpanNode(
                service_name="search-service",
                operation_name="execute_query",
                children=(
                    _SpanNode(
                        service_name="product-service",
                        operation_name="fetch_product_details",
                    ),
                    _SpanNode(
                        service_name="recommendation-service",
                        operation_name="rank_suggestions",
                    ),
                ),
            ),
        ),
    ),
    _SpanNode(
        service_name="api-gateway",
        operation_name="POST /api/v1/checkout",
        children=(
            _SpanNode(
                service_name="order-service",
                operation_name="finalize_order",
                children=(
                    _SpanNode(
                        service_name="shipping-service",
                        operation_name="create_shipment",
                    ),
                    _SpanNode(
                        service_name="notification-service",
                        operation_name="send_order_confirmation",
                    ),
                ),
            ),
        ),
    ),
)


class TraceGenerator:
    """Generates multi-span distributed traces with valid parent-child links."""

    def __init__(self, registry: ServiceRegistry, seed: int | None = None) -> None:
        self._registry = registry
        self._rng = random.Random(seed)

    def _random_hex(self, num_bits: int) -> str:
        width = num_bits // 4
        return f"{self._rng.getrandbits(num_bits):0{width}x}"

    def _resolve_service(self, preferred_name: str) -> SimulatedService:
        if preferred_name in self._registry.service_names:
            return self._registry.get_service(preferred_name)
        return self._registry.get_random_service()

    def _build_spans(
        self,
        node: _SpanNode,
        trace_id: str,
        parent_span_id: str | None,
        start_time: datetime,
        error_rate: float,
    ) -> tuple[list[TraceEvent], float, bool]:
        span_id = self._random_hex(64)
        svc = self._resolve_service(node.service_name)

        child_events: list[TraceEvent] = []
        cursor_ms = self._rng.uniform(2.0, 12.0)
        any_child_error = False

        for child in node.children:
            child_start = start_time + timedelta(milliseconds=cursor_ms)
            subtree_events, child_duration_ms, child_failed = self._build_spans(
                node=child,
                trace_id=trace_id,
                parent_span_id=span_id,
                start_time=child_start,
                error_rate=error_rate,
            )
            child_events.extend(subtree_events)
            cursor_ms += child_duration_ms + self._rng.uniform(1.0, 6.0)
            if child_failed:
                any_child_error = True

        own_work_ms = self._rng.uniform(5.0, 40.0)
        duration_ms = round(cursor_ms + own_work_ms, 2) if node.children else round(
            self._rng.uniform(8.0, 120.0), 2
        )

        self_failed = self._rng.random() < error_rate
        status = "ERROR" if (self_failed or any_child_error) else "OK"

        attributes: dict[str, Any] = {
            "service_id": svc.service_id,
            "environment": svc.environment,
            "region": svc.region,
            "version": svc.version,
            "span_kind": "SERVER" if parent_span_id is None else "INTERNAL",
        }
        if status == "ERROR":
            attributes["error.type"] = (
                "DownstreamServiceError" if any_child_error and not self_failed else "ServiceTimeoutError"
            )
            attributes["http.status_code"] = self._rng.choice((500, 502, 504))
        else:
            attributes["http.status_code"] = 200

        event = TraceEvent(
            event_id=str(uuid.uuid4()),
            timestamp=start_time,
            service_name=svc.service_name,
            trace_id=trace_id,
            span_id=span_id,
            parent_span_id=parent_span_id,
            operation_name=node.operation_name,
            duration_ms=duration_ms,
            status=status,
            attributes=attributes,
        )

        return [event, *child_events], duration_ms, status == "ERROR"

    def generate_trace(self, error_rate: float = 0.08) -> list[TraceEvent]:
        """Generate a complete distributed trace containing related spans."""
        if not 0.0 <= error_rate <= 1.0:
            raise ValueError(f"error_rate must be between 0.0 and 1.0, got {error_rate}")

        template = self._rng.choice(_TRACE_TEMPLATES)
        trace_id = self._random_hex(128)
        root_start = datetime.now(timezone.utc)

        events, _, _ = self._build_spans(
            node=template,
            trace_id=trace_id,
            parent_span_id=None,
            start_time=root_start,
            error_rate=error_rate,
        )
        return events

"""Deterministic service metadata enrichment reusing the existing ServiceRegistry."""

from __future__ import annotations

from typing import Any

from services.event_generator.service_registry import ServiceRegistry

_UNKNOWN_METADATA: dict[str, str] = {
    "service_id": "unknown",
    "environment": "unknown",
    "region": "unknown",
    "service_version": "unknown",
}


def build_service_metadata_map(service_count: int = 50) -> dict[str, dict[str, str]]:
    """Build deterministic service metadata directly from ServiceRegistry."""
    registry = ServiceRegistry(service_count=service_count)
    return {
        svc.service_name: {
            "service_id": svc.service_id,
            "environment": svc.environment,
            "region": svc.region,
            "service_version": svc.version,
        }
        for svc in registry.get_all_services()
    }


def enrich_event(
    event: dict[str, Any],
    metadata_map: dict[str, dict[str, str]],
) -> dict[str, Any]:
    """Attach deterministic service metadata without crashing on unknown services."""
    service_name = event.get("service_name", "")
    matched = metadata_map.get(service_name)

    enriched = dict(event)
    if matched is not None:
        enriched["service_metadata"] = dict(matched)
        enriched["enrichment_status"] = "matched"
        enriched.setdefault("environment", matched["environment"])
    else:
        fallback = dict(_UNKNOWN_METADATA)
        if event.get("environment"):
            fallback["environment"] = str(event["environment"])
        enriched["service_metadata"] = fallback
        enriched["enrichment_status"] = "unknown_service"

    enriched["processing_stage"] = "enriched"
    return enriched

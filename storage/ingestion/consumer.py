"""Kafka consumer builder with explicit manual offset management."""

from __future__ import annotations

from confluent_kafka import Consumer

from storage.config import StorageSettings


def create_storage_consumer(
    settings: StorageSettings,
    *,
    group_id: str | None = None,
    auto_offset_reset: str | None = None,
) -> Consumer:
    """Create a Kafka consumer with auto-commit disabled for safe dual-storage writes."""
    consumer = Consumer(
        {
            "bootstrap.servers": settings.kafka_bootstrap_servers,
            "group.id": group_id if group_id is not None else settings.storage_consumer_group,
            "auto.offset.reset": (
                auto_offset_reset
                if auto_offset_reset is not None
                else settings.storage_offset_reset
            ),
            "enable.auto.commit": False,
        }
    )
    consumer.subscribe(list(settings.topic_to_stream.keys()))
    return consumer

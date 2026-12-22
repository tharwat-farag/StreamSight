"""Kafka sink builders for processed events, aggregates, and DLQ topics."""

from __future__ import annotations

from pyflink.common.serialization import SimpleStringSchema
from pyflink.datastream.connectors.kafka import (
    DeliveryGuarantee,
    KafkaRecordSerializationSchema,
    KafkaSink,
)

from streaming.jobs.flink.config import FlinkJobConfig


def build_kafka_sink(config: FlinkJobConfig, topic: str) -> KafkaSink:
    """Create a KafkaSink writing UTF-8 JSON strings with AT_LEAST_ONCE semantics.

    NOTE: Exactly-once delivery is intentionally not claimed until transactional
    Kafka producer IDs, read_committed downstream consumers, and durable remote
    checkpoint storage are configured end-to-end.
    """
    serializer = (
        KafkaRecordSerializationSchema.builder()
        .set_topic(topic)
        .set_value_serialization_schema(SimpleStringSchema())
        .build()
    )
    return (
        KafkaSink.builder()
        .set_bootstrap_servers(config.kafka_bootstrap_servers)
        .set_record_serializer(serializer)
        .set_delivery_guarantee(DeliveryGuarantee.AT_LEAST_ONCE)
        .build()
    )

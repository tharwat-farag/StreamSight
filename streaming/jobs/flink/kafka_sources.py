"""Kafka source builders for the StreamSight Apache Flink job."""

from __future__ import annotations

from pyflink.common.serialization import SimpleStringSchema
from pyflink.datastream.connectors.kafka import KafkaOffsetsInitializer, KafkaSource

from streaming.jobs.flink.config import FlinkJobConfig


def _build_offset_initializer(offset_init: str) -> KafkaOffsetsInitializer:
    if offset_init == "earliest":
        return KafkaOffsetsInitializer.earliest()
    return KafkaOffsetsInitializer.latest()


def build_kafka_source(
    config: FlinkJobConfig,
    topic: str,
    group_suffix: str,
) -> KafkaSource:
    """Create a KafkaSource consuming UTF-8 JSON records without altering raw topics."""
    return (
        KafkaSource.builder()
        .set_bootstrap_servers(config.kafka_bootstrap_servers)
        .set_topics(topic)
        .set_group_id(f"{config.consumer_group}-{group_suffix}")
        .set_starting_offsets(_build_offset_initializer(config.offset_init))
        .set_value_only_deserializer(SimpleStringSchema())
        .build()
    )

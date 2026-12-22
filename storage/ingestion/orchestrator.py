"""Storage ingestion orchestrator consuming processed Kafka topics into ClickHouse & Iceberg."""

from __future__ import annotations

import argparse
import logging
import os
import signal
import sys
import threading
import time
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import boto3
from botocore.exceptions import ClientError

from reliability.config import load_reliability_settings
from reliability.deduplication import compute_event_identity
from reliability.failure_simulator import IdempotentDualStorageCoordinator
from reliability.idempotency import IngestionIdempotencyStore
from reliability.metrics import ReliabilityMetrics
from reliability.retry import RetryPolicy
from storage.clickhouse.client import create_clickhouse_client
from storage.clickhouse.schema import ensure_clickhouse_schema
from storage.clickhouse.writer import ClickHouseWriter
from storage.config import StorageSettings, load_storage_settings
from storage.iceberg.catalog import load_iceberg_catalog
from storage.iceberg.tables import ensure_iceberg_tables
from storage.iceberg.writer import IcebergWriter
from storage.ingestion.consumer import create_storage_consumer
from storage.ingestion.processor import DualStorageProcessor, DualStorageWriteError
from storage.schemas.mappings import MappingError, map_stream_payload

logger = logging.getLogger(__name__)


class SingleWriterLock:
    """Enforces a single active writer for the local SQLite Iceberg catalog."""

    def __init__(self, lock_path: Path) -> None:
        self._lock_path = lock_path
        self._file: Any | None = None

    def acquire(self) -> None:
        self._lock_path.parent.mkdir(parents=True, exist_ok=True)
        fh = open(self._lock_path, "a+b")
        try:
            if os.name == "nt":
                import msvcrt

                fh.seek(0)
                msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            fh.close()
            raise RuntimeError(
                f"Another storage writer already holds the SQLite catalog lock: {self._lock_path}"
            ) from exc
        self._file = fh

    def release(self) -> None:
        if self._file is None:
            return
        try:
            if os.name == "nt":
                import msvcrt

                self._file.seek(0)
                msvcrt.locking(self._file.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl

                fcntl.flock(self._file.fileno(), fcntl.LOCK_UN)
        finally:
            self._file.close()
            self._file = None

    def __enter__(self) -> SingleWriterLock:
        self.acquire()
        return self

    def __exit__(self, _exc_type: Any, _exc: Any, _tb: Any) -> None:
        self.release()


def ensure_minio_bucket(settings: StorageSettings) -> None:
    """Ensure the configured lakehouse bucket exists in MinIO."""
    s3 = boto3.client(
        "s3",
        endpoint_url=settings.minio_endpoint,
        aws_access_key_id=settings.minio_root_user,
        aws_secret_access_key=settings.minio_root_password,
        region_name=settings.minio_region,
    )
    try:
        s3.head_bucket(Bucket=settings.minio_bucket)
    except ClientError:
        s3.create_bucket(Bucket=settings.minio_bucket)
        logger.info("Created MinIO bucket: %s", settings.minio_bucket)


@dataclass(frozen=True)
class IngestionStats:
    """Summary counters returned when the storage ingestion loop terminates."""

    consumed_total: int
    written_clickhouse: int
    written_iceberg: int
    mapping_errors: int
    partial_failures: int
    failed_batches: int
    commits_completed: int
    elapsed_seconds: float


class StorageIngestionOrchestrator:
    """Polls processed Kafka topics, writes batches to ClickHouse + Iceberg, then commits offsets."""

    def __init__(
        self,
        settings: StorageSettings,
        *,
        consumer: Any,
        processor: DualStorageProcessor | None = None,
        coordinator: IdempotentDualStorageCoordinator | None = None,
        idempotency_store: IngestionIdempotencyStore | None = None,
        metrics: ReliabilityMetrics | None = None,
    ) -> None:
        if processor is None and coordinator is None:
            raise ValueError("Either processor or coordinator must be provided")
        self._settings = settings
        self._consumer = consumer
        self._processor = processor
        self._coordinator = coordinator
        self._idempotency_store = idempotency_store
        self._metrics = metrics or ReliabilityMetrics()
        self._stop_event = threading.Event()
        self.consumed_total = 0
        self.commits_completed = 0
        self._written_clickhouse = 0
        self._written_iceberg = 0
        self._mapping_errors = 0
        self._partial_failures = 0
        self._failed_batches = 0

    def request_stop(self) -> None:
        self._stop_event.set()

    def _parse_record(self, stream_name: str, raw_payload: str | bytes) -> dict[str, Any] | None:
        if self._processor is not None:
            return self._processor.parse_record(stream_name, raw_payload)
        try:
            return map_stream_payload(stream_name, raw_payload)
        except MappingError as exc:
            self._mapping_errors += 1
            self._metrics.events_invalid_total += 1
            logger.error("Failed to map Kafka record for stream=%s: %s", stream_name, exc)
            return None

    def _flush_buffers(self, buffers: dict[str, list[dict[str, Any]]]) -> None:
        total_pending = sum(len(v) for v in buffers.values())
        if total_pending == 0:
            return

        # Write every stream batch to BOTH ClickHouse and Iceberg BEFORE committing offsets.
        committed_keys_by_stream: dict[str, list[str]] = {}
        for stream_name, rows in list(buffers.items()):
            if not rows:
                continue
            if self._coordinator is not None:
                res = self._coordinator.write_and_commit(stream_name, rows)
                if not res.both_succeeded:
                    self._failed_batches += 1
                    ch_ok = res.clickhouse_written > 0 or res.clickhouse_skipped > 0
                    ice_ok = res.iceberg_written > 0 or res.iceberg_skipped > 0
                    if ch_ok != ice_ok:
                        self._partial_failures += 1
                    raise DualStorageWriteError(
                        f"Idempotent dual-storage write failed for stream={stream_name}",
                        stream_name=stream_name,
                        clickhouse_succeeded=ch_ok,
                        iceberg_succeeded=ice_ok,
                        cause=RuntimeError("One or more storage sinks failed after retries"),
                    )
                self._written_clickhouse += res.clickhouse_written
                self._written_iceberg += res.iceberg_written
                committed_keys_by_stream[stream_name] = [
                    compute_event_identity(stream_name, r) for r in rows
                ]
                logger.info(
                    "Persisted batch (idempotent) | stream=%s | ch_written=%d ch_skipped=%d | ice_written=%d ice_skipped=%d",
                    stream_name,
                    res.clickhouse_written,
                    res.clickhouse_skipped,
                    res.iceberg_written,
                    res.iceberg_skipped,
                )
            else:
                assert self._processor is not None
                ch_n, ice_n = self._processor.write_batch(stream_name, rows)
                self._written_clickhouse += ch_n
                self._written_iceberg += ice_n
                logger.info(
                    "Persisted batch | stream=%s | clickhouse=%d | iceberg=%d",
                    stream_name,
                    ch_n,
                    ice_n,
                )

        self._consumer.commit(asynchronous=False)
        self.commits_completed += 1
        if self._idempotency_store is not None:
            for stream_name, keys in committed_keys_by_stream.items():
                self._idempotency_store.mark_committed(stream_name, keys)
        buffers.clear()
        logger.info("Committed Kafka offsets after successful dual-storage flush")

    def run(
        self,
        *,
        max_messages: int | None = None,
        idle_exit_seconds: float | None = None,
    ) -> IngestionStats:
        start_time = time.monotonic()
        last_flush_time = start_time
        last_message_time = start_time
        buffers: dict[str, list[dict[str, Any]]] = defaultdict(list)

        logger.info(
            "Starting StreamSight storage ingestion | group=%s | topics=%s | batch_size=%d",
            self._settings.storage_consumer_group,
            list(self._settings.topic_to_stream.keys()),
            self._settings.storage_batch_size,
        )

        try:
            while not self._stop_event.is_set():
                msg = self._consumer.poll(timeout=0.5)
                now = time.monotonic()

                if msg is None:
                    pending = sum(len(v) for v in buffers.values())
                    if pending > 0 and (now - last_flush_time) >= self._settings.storage_flush_interval_seconds:
                        self._flush_buffers(buffers)
                        last_flush_time = time.monotonic()
                    if idle_exit_seconds is not None and (now - last_message_time) >= idle_exit_seconds:
                        break
                    continue

                if msg.error():
                    logger.error("Kafka consumer error: %s", msg.error())
                    continue

                last_message_time = now
                topic = msg.topic()
                stream_name = self._settings.topic_to_stream.get(topic)
                if stream_name is None:
                    logger.warning("Received message from unexpected topic=%s", topic)
                    continue

                self.consumed_total += 1
                row = self._parse_record(stream_name, msg.value())
                if row is not None:
                    buffers[stream_name].append(row)

                pending = sum(len(v) for v in buffers.values())
                if pending >= self._settings.storage_batch_size or (
                    now - last_flush_time
                ) >= self._settings.storage_flush_interval_seconds:
                    self._flush_buffers(buffers)
                    last_flush_time = time.monotonic()

                if max_messages is not None and self.consumed_total >= max_messages:
                    break

            # Final flush on clean shutdown.
            self._flush_buffers(buffers)
        except DualStorageWriteError:
            logger.error(
                "Aborting storage ingestion without committing uncommitted Kafka offsets"
            )
            raise
        finally:
            self._consumer.close()

        stats = IngestionStats(
            consumed_total=self.consumed_total,
            written_clickhouse=(
                self._processor.written_clickhouse
                if self._processor is not None
                else self._written_clickhouse
            ),
            written_iceberg=(
                self._processor.written_iceberg
                if self._processor is not None
                else self._written_iceberg
            ),
            mapping_errors=(
                self._processor.mapping_error_count
                if self._processor is not None
                else self._mapping_errors
            ),
            partial_failures=(
                self._processor.partial_failure_count
                if self._processor is not None
                else self._partial_failures
            ),
            failed_batches=(
                self._processor.failed_batch_count
                if self._processor is not None
                else self._failed_batches
            ),
            commits_completed=self.commits_completed,
            elapsed_seconds=round(time.monotonic() - start_time, 3),
        )
        logger.info("Storage ingestion stopped | stats=%s", stats)
        return stats


def _resolve_lock_path(settings: StorageSettings) -> Path:
    prefix = "sqlite:///"
    if settings.iceberg_catalog_uri.startswith(prefix):
        db_path = settings.iceberg_catalog_uri[len(prefix) :]
        if db_path and db_path != ":memory:":
            return Path(f"{db_path}.writer.lock")
    return Path("storage/iceberg/catalog.writer.lock")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="StreamSight ClickHouse + Apache Iceberg storage ingestion service."
    )
    parser.add_argument("--max-messages", type=int, default=None)
    parser.add_argument("--idle-exit-seconds", type=float, default=None)
    parser.add_argument("--group-id", type=str, default=None)
    parser.add_argument("--offset-reset", choices=("earliest", "latest"), default=None)
    parser.add_argument("--log-level", default="INFO")
    args = parser.parse_args(argv)

    logging.basicConfig(
        level=getattr(logging, args.log_level.upper(), logging.INFO),
        format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    )

    settings = load_storage_settings()
    rel_settings = load_reliability_settings()
    lock_path = _resolve_lock_path(settings)

    with SingleWriterLock(lock_path):
        ch_client = create_clickhouse_client(settings, database="default")
        ensure_clickhouse_schema(ch_client, settings.clickhouse_database)
        # Single retry authority lives in RetryPolicy inside IdempotentDualStorageCoordinator.
        ch_writer = ClickHouseWriter(
            ch_client,
            settings.clickhouse_database,
            max_retries=1,
            retry_backoff_seconds=rel_settings.initial_backoff_seconds,
        )

        ensure_minio_bucket(settings)
        catalog = load_iceberg_catalog(settings)
        ensure_iceberg_tables(catalog, settings.iceberg_namespace, settings.iceberg_warehouse)
        ice_writer = IcebergWriter(
            catalog,
            settings.iceberg_namespace,
            max_retries=1,
            retry_backoff_seconds=rel_settings.initial_backoff_seconds,
        )

        consumer = create_storage_consumer(
            settings,
            group_id=args.group_id,
            auto_offset_reset=args.offset_reset,
        )
        metrics = ReliabilityMetrics()
        retry_policy = RetryPolicy(
            max_attempts=rel_settings.max_retries,
            initial_backoff_seconds=rel_settings.initial_backoff_seconds,
            max_backoff_seconds=rel_settings.max_backoff_seconds,
            jitter_ratio=rel_settings.jitter_ratio,
        )
        idempotency_store = IngestionIdempotencyStore(rel_settings.idempotency_db_path)
        coordinator = IdempotentDualStorageCoordinator(
            ch_writer,
            ice_writer,
            idempotency_store,
            retry_policy=retry_policy,
            metrics=metrics,
        )
        orchestrator = StorageIngestionOrchestrator(
            settings,
            consumer=consumer,
            coordinator=coordinator,
            idempotency_store=idempotency_store,
            metrics=metrics,
        )

        def _handle_signal(signum: int, _frame: Any) -> None:
            logger.info("Signal %s received; requesting graceful shutdown", signum)
            orchestrator.request_stop()

        signal.signal(signal.SIGINT, _handle_signal)
        if hasattr(signal, "SIGTERM"):
            signal.signal(signal.SIGTERM, _handle_signal)

        try:
            orchestrator.run(
                max_messages=args.max_messages,
                idle_exit_seconds=args.idle_exit_seconds,
            )
            metrics.emit_log("storage_ingestion_shutdown_metrics")
        finally:
            idempotency_store.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())

# StreamSight – Day 5: Reliability & Data Quality Engineering

This document captures the Day 5 reliability, data quality, idempotency, retry/backoff, DLQ inspection, controlled replay, reconciliation, and bounded failure-simulation layer for **StreamSight – Real-Time Cloud Observability Data Platform**.

Built cleanly on top of Day 4 commit `9d235bd` without modifying Day 1–4 infrastructure, Kafka topics, offsets, volumes, or the active Apache Flink job (`50a5f748fd801df3f9349d9150eced67`).

---

## 1. Architecture & Code Layout

```text
reliability/
├── __init__.py
├── config.py             # Immutable ReliabilitySettings & env loader
├── metrics.py            # 13 structured reliability metric counters
├── deduplication.py      # Deterministic identity & cross-batch deduplicator
├── idempotency.py        # Persistent SQLite per-sink idempotency ledger
├── retry.py              # Bounded exponential backoff + jitter + error classifier
├── quality.py            # Data quality rules for all 6 event/aggregate contracts
├── dlq.py                # Read-only DLQ inspector & error categorizer
├── replay.py             # Controlled, loop-safe replay with audit metadata
├── reconciliation.py     # Record-level ID reconciliation across CH & Iceberg
└── failure_simulator.py  # IdempotentDualStorageCoordinator (Scenarios A/B/C/D)
```

---

## 2. Deduplication & Idempotency Strategy

- **Event identity (`compute_event_identity`):**
  - `logs`, `metrics`, `traces`: exact existing `event_id` (UUIDv4).
  - `log_aggregates`: SHA-256 of `(stream_name, service_name, window_start, window_end)`.
  - `metric_aggregates`: SHA-256 of `(stream_name, service_name, metric_name, metric_type, window_start, window_end)`.
  - `trace_aggregates`: SHA-256 of `(stream_name, service_name, window_start, window_end)`.
  - No artificial fields are added to existing event contracts.
- **Persistent Idempotency Ledger (`IngestionIdempotencyStore`):**
  - SQLite table `ingestion_idempotency(stream_name, identity_key, clickhouse_written, iceberg_written, committed, updated_at)`.
  - When a dual-storage batch fails partially, retries consult the ledger and **skip the sink that already succeeded**, preventing duplicate writes on retry while keeping Kafka offsets uncommitted until both sinks acknowledge.
  - **Implemented vs theoretical guarantee:** Delivery semantics remain **`AT_LEAST_ONCE`**, NOT distributed two-phase-commit exactly-once. If the process crashes in the tiny window *after* a sink insert succeeds and *before* SQLite marks `*_written = 1`, a replay can still insert a duplicate row into ClickHouse `MergeTree` (kept transparent rather than hidden by `ReplacingMergeTree`).

---

## 3. Data Quality Framework (`quality.py`)

Validates all six actual Day 2/Day 3 schemas and returns structured `QualityResult(passed, stream_name, rule_name, field, reason, event_id)`:

- `logs` / `metrics` / `traces`: reuses `streaming.schemas.{LogEvent, MetricEvent, TraceEvent}.from_dict`.
- `log_aggregates`: UTC `window_start < window_end`, non-empty `service_name`, non-negative integer counts, `error_count <= total_count`, `counts_by_level` is a `dict`.
- `metric_aggregates`: UTC `window_start < window_end`, `observation_count >= 0`, finite `min_value <= max_value`, valid `metric_type`, and **`Counter` `avg_value` must remain `null`**.
- `trace_aggregates`: UTC `window_start < window_end`, non-negative counts, `error_span_count <= span_count`, `root_span_count <= span_count`, finite non-negative `avg_span_duration_ms` and `max_span_duration_ms`.

---

## 4. Retry & Exponential Backoff (`retry.py`)

- Configurable `max_attempts`, `initial_backoff_seconds`, `max_backoff_seconds`, and `jitter_ratio`.
- Classifies **permanent** errors (`ValueError`, `TypeError`, `KeyError`) to abort immediately without retrying poison payloads.
- Classifies **transient** errors (`TimeoutError`, `ConnectionError`, `OSError`, `RuntimeError`, SQLite `locked`/`busy`) to retry with capped exponential backoff + jitter.

---

## 5. DLQ Management & Controlled Replay

- **DLQ inspection (`dlq.py`):** Read-only consumer (`enable.auto.commit=False`, fresh ephemeral group ID) inspects `telemetry.logs.dlq`, `telemetry.metrics.dlq`, and `telemetry.traces.dlq` without deleting or modifying any records. Categorizes errors into `malformed_json`, `missing_required_field`, `invalid_timestamp`, `invalid_duration`, `invalid_identifier`, `schema_validation`, `empty_payload`, or `other`.
- **Controlled replay (`replay.py`):** Preserves original `event_id` and `timestamp`, attaches `_replay_metadata` (`replayed`, `replay_attempt`, `replay_reason`, `replayed_at`), enforces `max_replay_attempts` to prevent infinite replay loops, and supports `dry_run=True`. Never resets existing consumer group offsets.

---

## 6. Dual-Storage Failure Scenarios Verified

Implemented and tested in `IdempotentDualStorageCoordinator`:
- **Scenario A (ClickHouse OK, Iceberg FAIL):** Offset NOT committed; retry skips ClickHouse (0 duplicates written) and persists to Iceberg before committing. *(Verified both in unit tests AND live against ClickHouse + Iceberg.)*
- **Scenario B (ClickHouse FAIL, Iceberg OK):** Offset NOT committed; retry skips Iceberg and persists to ClickHouse before committing.
- **Scenario C (Both FAIL):** Bounded retries, no offset commit, clear failure metrics.
- **Scenario D (Restart Recovery):** Re-opening persisted SQLite idempotency ledger skips already-persisted records across process restarts.

---

## 7. Reliability Metrics (`metrics.py`)

Tracks all 13 structured counters (emitted as JSON logs via `emit_log()`):
`events_received_total`, `events_valid_total`, `events_invalid_total`, `events_duplicate_total`, `retry_attempts_total`, `retry_failures_total`, `dlq_events_total`, `replayed_events_total`, `clickhouse_write_failures_total`, `iceberg_write_failures_total`, `partial_storage_failures_total`, `successful_offset_commits_total`, `reconciliation_missing_events_total`.

---

## 8. Verified Test & Chaos Simulation Results

### Automated Tests
| Suite | Environment | Result | Duration |
|---|---|---|---|
| Day 5 Unit Tests (`test_reliability_day5.py`) | Host `.venv` | **8/8 OK** | `0.140s` |
| All Unit Tests (`tests/unit`) | Host `.venv` | **48 ran, 47 OK, 1 skipped** (`pyarrow` DLL blocked on host; verified in Linux) | `1.915s` |
| Day 5 Integration Tests (`test_reliability_day5.py`) | Linux (`streamsight_default`, isolated catalog DB) | **3/3 OK** | `8.983s` |
| Day 2 Integration Tests (`test_kafka_pipeline.py`) | Host `.venv` | **1/1 OK** | `0.852s` |
| Day 3 Integration Tests (`test_flink_pipeline.py`) | Host `.venv` | **2/2 OK** | `1.918s` |

### Bounded Failure / Chaos Simulations
| Simulation | Result |
|---|---|
| Stop ClickHouse → verify `/ping` down → start → verify `/ping` | `clickhouse_down_confirmed=True` → **`clickhouse_restored=Ok.`** (healthy) |
| Stop MinIO → verify `/minio/health/live` down → start → verify health | `minio_down_confirmed=True` → **`minio_restored_status=200`** (healthy) |
| Day 1–4 health after chaos | All 7 containers running/healthy; Flink JobID `50a5f748fd801df3f9349d9150eced67`: **`303/303` checkpoints completed, `0` failed, `FLINK_NO_EXCEPTION=True`** |

---

## 9. Exact Windows PowerShell Commands

```powershell
# Run Day 5 unit tests
.\.venv\Scripts\python.exe -m unittest discover -s tests/unit -p "test_reliability_day5.py" -v

# Run Day 5 integration tests inside Linux storage container
$env:PATH = "C:\Program Files\Docker\Docker\resources\bin;" + $env:PATH
docker run --rm --network streamsight_default -v "${PWD}:/app:ro" `
  --env-file "${PWD}\.env" `
  -e KAFKA_BOOTSTRAP_SERVERS=kafka:9092 -e CLICKHOUSE_HOST=clickhouse -e CLICKHOUSE_PORT=8123 `
  -e MINIO_ENDPOINT=http://minio:9000 -e ICEBERG_CATALOG_URI=sqlite:////tmp/it_d5_catalog.db `
  streamsight-storage-ingestor:day4 `
  python -m unittest discover -s tests/integration -p "test_reliability_day5.py" -v

# Read-only DLQ inspection across all 3 DLQ topics
.\.venv\Scripts\python.exe -c "from reliability.dlq import DLQ_TOPICS, inspect_dlq_topic; [print(inspect_dlq_topic('localhost:29092', t)) for t in DLQ_TOPICS]"
```

---

## 10. Known Limitations

1. **`AT_LEAST_ONCE` semantics:** SQLite idempotency tracking eliminates duplicate writes on retried partial failures, but does not provide a distributed 2PC transaction across ClickHouse and Iceberg.
2. **SQLite idempotency ledger is single-writer local dev only:** Use PostgreSQL (or another transactional store) for multi-writer production ingestion.
3. **Host `pyarrow` DLL policy:** Windows Application Control blocks `.venv` `pyarrow.lib`; run live Iceberg/PyArrow reconciliation and integration tests inside `streamsight-storage-ingestor:day4`.
4. **Live ingestor integration (resolved in Day 5.1):** See Section 11 below.

---

## 11. Day 5.1 – Live Coordinator Integration

`IdempotentDualStorageCoordinator` is now wired directly into the live `streamsight-storage-ingestor` execution path:

- **Execution path (`storage/ingestion/orchestrator.py`):**
  1. `main()` initializes `IngestionIdempotencyStore` at `/var/lib/iceberg/idempotency.db` (persisted on the existing `streamsight_iceberg_catalog` named volume).
  2. `ClickHouseWriter` and `IcebergWriter` run with `max_retries=1` so `RetryPolicy` inside `IdempotentDualStorageCoordinator` is the single retry authority (exponential backoff, max delay cap `10.0s`, jitter `0.2`, transient vs permanent error classification).
  3. `StorageIngestionOrchestrator._flush_buffers()` flushes each stream batch through `coordinator.write_and_commit(stream_name, rows)` without committing offsets per stream.
  4. Synchronous `consumer.commit(asynchronous=False)` runs **only after all streams in the flush buffer succeed on both ClickHouse and Iceberg**, then calls `idempotency_store.mark_committed(...)`.
  5. Preserves all six Kafka topics, consumer group `streamsight-storage-v1`, `enable.auto.commit=False`, and `AT_LEAST_ONCE` delivery semantics.
- **Docker Compose update (`docker-compose.yml`):**
  - Mounted `./reliability:/app/reliability:ro` and configured `RELIABILITY_IDEMPOTENCY_DB=/var/lib/iceberg/idempotency.db` plus retry env vars.
  - Recreated only `streamsight-storage-ingestor` (Kafka, Schema Registry, Flink, ClickHouse, and MinIO untouched).
- **Live Verification Evidence (`streamsight-storage-ingestor`):**
  - Logs confirmed: `Persisted batch (idempotent) | stream=logs | ch_written=3 ch_skipped=0 | ice_written=3 ice_skipped=0`, plus `metric_aggregates`, `log_aggregates`, `trace_aggregates`, followed by `Committed Kafka offsets after successful dual-storage flush`.
  - After restarting `streamsight-storage-ingestor`, SQLite `/var/lib/iceberg/idempotency.db` preserved all rows: `[('log_aggregates', 1, 1, 1, 1), ('logs', 3, 3, 3, 3), ('metric_aggregates', 1, 1, 1, 1), ('metrics', 2, 2, 2, 2), ('trace_aggregates', 1, 1, 1, 1), ('traces', 4, 4, 4, 4)]`.
  - Live reconciliation (`reconcile_live_storage`) across ClickHouse & Iceberg:
    - `logs`: `expected=3 ch=3 (dups=0) ice=3 (dups=0) complete=True`
    - `metrics`: `expected=2 ch=2 (dups=0) ice=2 (dups=0) complete=True`
    - `traces`: `expected=4 ch=4 (dups=0) ice=4 (dups=0) complete=True`

# StreamSight – Day 4: Storage & Lakehouse Engineering

This document captures the Day 4 implementation of the **ClickHouse** real-time analytical store, **MinIO** S3-compatible object storage (built locally from official source), **Apache Iceberg** historical lakehouse (PyIceberg + SQLite `SqlCatalog` + Parquet), and the decoupled dual-storage Kafka ingestion service (`streamsight-storage-ingestor`).

Built on top of the verified Day 3 commit (`cdd29b4`) without modifying or restarting Kafka, Schema Registry, or the active Apache Flink job (`50a5f748fd801df3f9349d9150eced67`).

---

## 1. Architecture Diagram

```text
50 Simulated Microservices (Day 2 Event Generator)
                      |
                      v
          Raw Kafka Topics (Day 1)
  telemetry.logs | telemetry.metrics | telemetry.traces
                      |
                      v
   Apache Flink 1.20.1 / PyFlink 1.20.1 (Day 3)
                      |
        +-------------+-------------+
        |                           |
        v                           v
 Processed Topics           Analytics Topics
 - processed.logs           - analytics.log_aggregates
 - processed.metrics        - analytics.metric_aggregates
 - processed.traces         - analytics.trace_aggregates
        |                           |
        +-------------+-------------+
                      |
                      v
   Storage Ingestion Service (streamsight-storage-ingestor)
   Consumer group: streamsight-storage-v1
   Manual offset commit ONLY after BOTH writes succeed
                      |
        +-------------+-------------+
        |                           |
        v                           v
   ClickHouse 24.8               MinIO (S3 API :9002 / Console :9001)
   (HTTP :8123 / Native :9000)   Bucket: streamsight-lakehouse
   DB: streamsight (MergeTree)      |
                                    v
                              Apache Iceberg v2 (Parquet)
                              Catalog: PyIceberg SQLite SqlCatalog
                              Named Volume: streamsight_iceberg_catalog
```

---

## 2. Storage Architecture Decisions & Versions

| Component | Image / Package | Version / Source |
|---|---|---|
| **ClickHouse** | `clickhouse/clickhouse-server:24.8.12.28-alpine` | `24.8.12.28-alpine` (HTTP `8123:8123`, Native `9000:9000`) |
| **MinIO** | `streamsight-minio:RELEASE.2025-09-07T16-13-09Z` | Built locally from official `https://github.com/minio/minio` tag `RELEASE.2025-09-07T16-13-09Z` (dereferenced commit `07c3a429bfed433e49018cb0f78a52145d4bedeb`, Go `1.24.2`, non-root `minio:minio` UID `10001`) |
| **Storage Ingestor** | `streamsight-storage-ingestor:day4` | `python:3.12-slim` with `confluent-kafka==2.16.2`, `python-dotenv==1.2.4`, `clickhouse-connect==1.14.0`, `pyiceberg[sql-sqlite,s3fs,pyarrow]==0.11.1`, `pyarrow==27.0.0`, `boto3==1.43.117`, `s3fs==2026.9.0`, `SQLAlchemy==2.1.10` |

### Key Decisions
1. **MinIO official source build:** MinIO removed public free community container images from Docker Hub and restricted anonymous Quay.io pulls. We built the pinned official release tag locally via `infrastructure/minio/Dockerfile` (verifying the dereferenced commit SHA `07c3a429bfed433e49018cb0f78a52145d4bedeb` during build).
2. **Host port conflict resolution:** ClickHouse occupies host port `9000` (Native protocol) and `8123` (HTTP). MinIO keeps internal S3 port `9000` mapped to host **`9002:9000`**, and Console on **`9001:9001`**.
3. **Linux container for storage ingestion:** Windows Application Control blocked the host `.venv` `pyarrow.lib` DLL. Running PyIceberg/PyArrow inside `streamsight-storage-ingestor:day4` (Python 3.12 Linux) resolves this cleanly while keeping the Day 3 Flink image untouched.
4. **Decoupled ingestion:** Independent Python consumer group `streamsight-storage-v1` consumes the 6 processed/analytics Kafka topics without altering or restarting the Day 3 Flink job.
5. **SQLite `SqlCatalog` (local dev):** Persisted on dedicated Docker named volume `streamsight_iceberg_catalog` (`/var/lib/iceberg/catalog.db`) with `SingleWriterLock` enforcement. *Not intended for multi-writer production* (use a REST/PostgreSQL/Glue/Nessie catalog in production).
6. **MergeTree over ReplacingMergeTree:** Plain `MergeTree` keeps duplicate deliveries under `AT_LEAST_ONCE` semantics visible instead of silently masking them.

---

## 3. ClickHouse Database & Table Schemas (`streamsight`)

All six tables use `ENGINE = MergeTree`, `PARTITION BY toYYYYMM(...)`, `DateTime64(6, 'UTC')`, `LowCardinality(String)`, and `Nullable(...)` strictly where the Day 2/3 contract allows nulls. No unavailable fields (such as `host`) are invented.

| Table | Order By | Key Columns |
|---|---|---|
| `streamsight.logs` | `(service_name, timestamp, event_id)` | `event_id`, `timestamp`, `service_name`, `service_id`, `environment`, `region`, `service_version`, `enrichment_status`, `level`, `message`, `trace_id` (Nullable), `span_id` (Nullable), `metadata_json`, `processed_at`, `processing_stage`, `source_topic` |
| `streamsight.metrics` | `(service_name, metric_name, timestamp, event_id)` | `event_id`, `timestamp`, `service_name`, `service_id`, `environment`, `region`, `service_version`, `enrichment_status`, `metric_name`, `metric_type`, `metric_value`, `unit`, `labels_json`, `processed_at`, `processing_stage`, `source_topic` |
| `streamsight.traces` | `(service_name, timestamp, trace_id, span_id)` | `event_id`, `timestamp`, `trace_id`, `span_id`, `parent_span_id` (Nullable), `service_name`, `service_id`, `environment`, `region`, `service_version`, `enrichment_status`, `operation_name`, `duration_ms`, `status`, `attributes_json`, `processed_at`, `processing_stage`, `source_topic` |
| `streamsight.log_aggregates` | `(service_name, window_start, window_end)` | `window_start`, `window_end`, `service_name`, `total_count`, `error_count`, `counts_by_level_json` |
| `streamsight.metric_aggregates` | `(service_name, metric_name, metric_type, window_start)` | `window_start`, `window_end`, `service_name`, `metric_name`, `metric_type`, `unit`, `observation_count`, `min_value`, `max_value`, `avg_value` (Nullable), `counter_delta` (Nullable) |
| `streamsight.trace_aggregates` | `(service_name, window_start, window_end)` | `window_start`, `window_end`, `service_name`, `unique_trace_count`, `span_count`, `root_span_count`, `error_span_count`, `avg_span_duration_ms`, `max_span_duration_ms`, `aggregation_scope` |

---

## 4. MinIO Bucket Structure & Apache Iceberg Tables

- **Bucket:** `streamsight-lakehouse`
- **Warehouse Layout:**
  ```text
  s3://streamsight-lakehouse/warehouse/
  ├── logs/{data/*.parquet, metadata/*.json|*.avro}
  ├── metrics/{data/*.parquet, metadata/*.json|*.avro}
  ├── traces/{data/*.parquet, metadata/*.json|*.avro}
  ├── log_aggregates/{data/*.parquet, metadata/*.json|*.avro}
  ├── metric_aggregates/{data/*.parquet, metadata/*.json|*.avro}
  └── trace_aggregates/{data/*.parquet, metadata/*.json|*.avro}
  ```
- **Format & Partitioning:** Iceberg v2, Parquet default format, daily UTC event-time partitioning (`event_day` on `timestamp` for processed tables; `window_day` on `window_start` for aggregate tables). Avoids high-cardinality partitions on `service_name` or `trace_id`.
- **Catalog:** `PyIceberg SqlCatalog` (`streamsight`) using `PyArrowFileIO` with `s3.path-style-access=true` and `AWS_EC2_METADATA_DISABLED=true`.

---

## 5. Dual-Storage Ingestion Reliability & Delivery Semantics

Implemented in `storage/ingestion/`:
- `consumer.py`: `enable.auto.commit=False`, consumer group `streamsight-storage-v1`, subscribes to all 6 processed/analytics topics.
- `processor.py`: `DualStorageProcessor` deduplicates duplicate `event_id` values within each processed-event batch, writes to ClickHouse (with bounded exponential backoff retries), then writes to Iceberg (with retries). Raises `DualStorageWriteError` on any partial or total failure.
- `orchestrator.py`: `SingleWriterLock` guards the SQLite catalog; synchronous `consumer.commit(asynchronous=False)` runs **only after BOTH ClickHouse and Iceberg succeed** for every stream in the flush buffer.
- **Delivery Semantics:** **`AT_LEAST_ONCE`** (NOT exactly-once). If ClickHouse succeeds and Iceberg fails, Kafka offsets remain uncommitted so the batch is replayed on recovery; downstream analytical queries can deduplicate by `event_id` on `MergeTree` tables when needed.

---

## 6. Environment Variables

Defined in `.env.example` (secrets live only in ignored `.env`, never hardcoded in Compose or Python):
- `CLICKHOUSE_HOST`, `CLICKHOUSE_PORT`, `CLICKHOUSE_NATIVE_PORT`, `CLICKHOUSE_DATABASE`, `CLICKHOUSE_USER`, `CLICKHOUSE_PASSWORD`
- `MINIO_ENDPOINT`, `MINIO_ROOT_USER`, `MINIO_ROOT_PASSWORD`, `MINIO_BUCKET`, `MINIO_REGION`
- `ICEBERG_CATALOG_NAME`, `ICEBERG_NAMESPACE`, `ICEBERG_WAREHOUSE`
- `STORAGE_CONSUMER_GROUP`, `STORAGE_OFFSET_RESET`, `STORAGE_BATCH_SIZE`, `STORAGE_FLUSH_INTERVAL_SECONDS`, `STORAGE_MAX_RETRIES`, `STORAGE_RETRY_BACKOFF_SECONDS`

---

## 7. Verified Test & Live E2E Results

### Automated Tests
| Suite | Environment | Command | Result |
|---|---|---|---|
| Day 4 Unit Tests | Linux (`streamsight-storage-ingestor:day4`) | `python -m unittest discover -s tests/unit -p "test_storage_day4.py" -v` | **7/7 OK** (`0.058s`) |
| Day 4 Integration Tests | Linux (`streamsight_default`, isolated SQLite catalog) | `python -m unittest discover -s tests/integration -p "test_storage_day4.py" -v` | **3/3 OK** (`2.213s`) |
| Day 2 Integration Tests | Host `.venv` | `python -m unittest discover -s tests/integration -p "test_kafka_pipeline.py" -v` | **1/1 OK** (`0.951s`) |
| Day 3 Integration Tests | Host `.venv` | `python -m unittest discover -s tests/integration -p "test_flink_pipeline.py" -v` | **2/2 OK** (`2.524s`) |

*(Partial-write test `test_partial_write_clickhouse_ok_iceberg_fail_does_not_commit_offsets` explicitly confirms ClickHouse OK + Iceberg FAIL leaves `consumer.commits == 0`.)*

### Container Restart Persistence Verification
Restarted `streamsight-clickhouse`, `streamsight-minio`, and `streamsight-storage-ingestor` (Kafka, Schema Registry, and Flink untouched):
- ClickHouse healthy, MinIO healthy (`96` objects, `21` Parquet files persisted).
- Exact row parity after restart across all 6 tables (`logs: 145`, `metrics: 50`, `traces: 109`, `log_aggregates: 23`, `metric_aggregates: 12`, `trace_aggregates: 13`) with snapshots preserved and incrementing (`6, 4, 5, 2, 2, 2`).

### Live E2E Record-Level Reconciliation
Injected unique fresh Day 2 events (`seed=404`) + watermark-advancing events (`+10m`) through Kafka → Flink (`50a5f748fd801df3f9349d9150eced67`) → Processed Topics → `streamsight-storage-ingestor` → ClickHouse & Iceberg:
- `logs`: expected `4`, ClickHouse `4`, Iceberg `4`, **`exact_match=True`**
- `metrics`: expected `3`, ClickHouse `3`, Iceberg `3`, **`exact_match=True`**
- `traces`: expected `5`, ClickHouse `5`, Iceberg `5`, **`exact_match=True`**
- Aggregate tables after watermark close: `log_aggregates=29` (3 snapshots), `metric_aggregates=17` (3 snapshots), `trace_aggregates=19` (3 snapshots) — exact 1:1 ClickHouse/Iceberg parity.
- Day 3 Flink job `50a5f748fd801df3f9349d9150eced67`: **`264/264` checkpoints completed, `0` failed, `NO EXCEPTION`**.

---

## 8. Exact Windows PowerShell Commands

```powershell
$env:PATH = "C:\Program Files\Docker\Docker\resources\bin;" + $env:PATH

# Rebuild MinIO from official source (already built)
docker build -t streamsight-minio:RELEASE.2025-09-07T16-13-09Z infrastructure/minio

# Rebuild storage ingestor image (already built)
docker build -t streamsight-storage-ingestor:day4 infrastructure/storage

# Validate Compose and start only Day 4 services
docker compose -f docker-compose.yml config --quiet
docker compose -f docker-compose.yml up -d --no-recreate --no-deps clickhouse minio storage-ingestor

# Health checks
Invoke-RestMethod -Uri "http://localhost:8123/ping"
(Invoke-WebRequest -Uri "http://localhost:9002/minio/health/live" -UseBasicParsing).StatusCode
(Invoke-WebRequest -Uri "http://localhost:9001" -UseBasicParsing).StatusCode

# Run Day 4 unit & integration tests inside Linux container
docker run --rm -v "${PWD}:/app:ro" streamsight-storage-ingestor:day4 `
  python -m unittest discover -s tests/unit -p "test_storage_day4.py" -v

docker run --rm --network streamsight_default -v "${PWD}:/app:ro" `
  --env-file "${PWD}\.env" `
  -e KAFKA_BOOTSTRAP_SERVERS=kafka:9092 -e CLICKHOUSE_HOST=clickhouse -e CLICKHOUSE_PORT=8123 `
  -e MINIO_ENDPOINT=http://minio:9000 -e ICEBERG_CATALOG_URI=sqlite:////tmp/it_catalog.db `
  streamsight-storage-ingestor:day4 `
  python -m unittest discover -s tests/integration -p "test_storage_day4.py" -v
```

---

## 9. Known Limitations & Troubleshooting

1. **`AT_LEAST_ONCE` delivery semantics:** Partial-write replays can insert duplicate rows into ClickHouse `MergeTree` tables (deduplicate downstream by `event_id` when exact counts are required).
2. **SQLite Iceberg catalog is single-writer:** Do not run multiple `streamsight-storage-ingestor` replicas against `catalog.db`. Migrate to a REST/PostgreSQL catalog for multi-writer production.
3. **Windows host `pyarrow` DLL blocked:** Run PyArrow/PyIceberg commands and Day 4 tests inside `streamsight-storage-ingestor:day4` on Windows machines enforcing Application Control.
4. **MinIO image source:** Built locally from official GitHub source (`RELEASE.2025-09-07T16-13-09Z`) because public anonymous `minio/minio` pulls are no longer available.
5. **No healthcheck on `streamsight-storage-ingestor` / `schema-registry` / `flink-taskmanager`:** Monitor ingestor logs via `docker logs -f streamsight-storage-ingestor`.

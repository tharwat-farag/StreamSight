# StreamSight – Day 6: Apache Airflow Orchestration & Workflow Automation

## 1. Overview & Architecture

Day 6 adds an **Apache Airflow 2.10.5** orchestration layer to manage StreamSight's scheduled validation, storage reconciliation, DLQ monitoring, controlled recovery planning, and backfill planning workflows.

**Critical architectural boundary:**
- **Apache Kafka** remains the event transport layer.
- **Apache Flink 1.20.1** remains responsible for real-time stream processing.
- **ClickHouse** remains the real-time analytical storage engine.
- **MinIO + Apache Iceberg** remain the lakehouse storage layer.
- **Python Storage Ingestor** (`streamsight-storage-ingestor`) remains responsible for live dual-storage ingestion.
- **Apache Airflow** orchestrates scheduled and manual operational workflows only — real-time event processing is **not** moved into Airflow.

```text
Live Pipeline (unchanged):
  Event Generator -> Kafka -> Flink 1.20.1 -> Processed/Analytics Topics -> Storage Ingestor -> ClickHouse + Iceberg/MinIO

Orchestration Layer (Day 6):
  Airflow 2.10.5 (LocalExecutor + Postgres 16)
    ├── streamsight_daily_data_quality     (@daily)
    ├── streamsight_storage_reconciliation (0 */6 * * *)
    ├── streamsight_dlq_monitoring         (0 * * * *, strictly read-only)
    ├── streamsight_recovery_workflow      (manual only, dry_run=True default)
    └── streamsight_backfill_workflow      (manual only, dry_run=True default)
```

---

## 2. Airflow Infrastructure & Configuration

Added to `docker-compose.yml` without modifying or restarting Day 1–5 services:

| Service | Container | Image | Purpose | Host Port |
|---|---|---|---|---|
| `airflow-postgres` | `streamsight-airflow-postgres` | `postgres:16-alpine` | Dedicated Airflow metadata database (`airflow_postgres_data` volume) | Internal (`5432`) |
| `airflow-init` | `streamsight-airflow-init` | `streamsight-airflow:2.10.5-py312` | Runs `airflow db migrate` and creates admin user (`restart: "no"`) | — |
| `airflow-webserver` | `streamsight-airflow-webserver` | `streamsight-airflow:2.10.5-py312` | Web UI & REST API (`LocalExecutor`) | `http://localhost:8085` |
| `airflow-scheduler` | `streamsight-airflow-scheduler` | `streamsight-airflow:2.10.5-py312` | DAG parsing, scheduling, and task execution (`LocalExecutor`) | Internal |

### Custom Image (`infrastructure/airflow/Dockerfile`)
- Base image: `apache/airflow:2.10.5-python3.12`
- `ENV PYTHONPATH=/opt/airflow/project`
- Python requirements (`infrastructure/airflow/requirements-airflow.txt`):
  - `confluent-kafka==2.16.2`
  - `clickhouse-connect==1.14.0`
  - `pyiceberg[pyarrow]==0.11.1`
  - `pyarrow==19.0.1`

### Key Compatibility Fixes
1. **SQLAlchemy conflict avoided:** Installing `pyiceberg[sql-sqlite,s3fs,pyarrow]` upgraded `SQLAlchemy` from `1.4.54` to `2.1.10`, breaking Airflow 2.10.5's `flask-appbuilder`. Instead, `streamsight_common.py` copies `catalog.db` to a temporary file, queries `iceberg_tables` with stdlib `sqlite3`, and loads tables read-only via `StaticTable.from_metadata`. This also eliminates SQLite lock contention with the single-writer `streamsight-storage-ingestor`.
2. **PyArrow `19.0.1` pin:** The base image's preinstalled `pyarrow==19.0.0` raised `OSError: Repetition level histogram size mismatch` when reading Parquet files written by `streamsight-storage-ingestor` (`pyarrow==27.0.0`). Installing `pyarrow==27.0.0` was incompatible with Airflow's `numpy==1.26.4`. Pinning `pyarrow==19.0.1` resolves the Parquet bug while preserving full compatibility with `numpy==1.26.4`, `pandas==2.1.4`, and `SQLAlchemy==1.4.54`.

### Persistent Volumes & Mounts
- `airflow_postgres_data`: dedicated Postgres volume for Airflow metadata (separate from the Iceberg SQLite catalog).
- `airflow_logs`: dedicated volume for Airflow task/scheduler logs.
- Read-only mounts into `airflow-webserver` and `airflow-scheduler`:
  - `./orchestration/airflow/dags`
  - `./orchestration/airflow/plugins`
  - `./storage`, `./reliability`, `./streaming`, `./services`
  - `iceberg_catalog:/var/lib/iceberg:ro`

### Environment Variables (`.env.example`)
Added Day 6 template variables (`.env` was not modified):
- `AIRFLOW_DB_USER`, `AIRFLOW_DB_PASSWORD`, `AIRFLOW_DB_NAME`
- `AIRFLOW_ADMIN_USER`, `AIRFLOW_ADMIN_PASSWORD`, `AIRFLOW_ADMIN_EMAIL`
- `AIRFLOW_PORT=8085`
- `AIRFLOW_FERNET_KEY`, `AIRFLOW_WEBSERVER_SECRET_KEY`

---

## 3. Shared Helper & Implemented DAGs

All DAGs live under `orchestration/airflow/dags/` and reuse existing `storage/` and `reliability/` modules via `streamsight_common.py`. All DAGs configure `max_active_runs=1`, bounded retries, retry delays, and execution timeouts.

### `streamsight_common.py`
- Reuses existing `storage/` and `reliability/` contracts directly (no duplicate validation/reconciliation logic).
- Reads Iceberg catalog strictly read-only (`sqlite3` snapshot copy + `StaticTable.from_metadata`).
- Reads `idempotency.db` strictly read-only (`sqlite3` `?mode=ro`).

### DAG 1: `streamsight_daily_data_quality` (`@daily`)
- Checks ClickHouse connectivity and Iceberg catalog/storage accessibility.
- Verifies all 6 expected tables exist (`logs`, `metrics`, `traces`, `log_aggregates`, `metric_aggregates`, `trace_aggregates`).
- Runs existing data quality validation logic and produces a structured report; fails on critical validation errors.

### DAG 2: `streamsight_storage_reconciliation` (`0 */6 * * *`)
- Checks both ClickHouse and Iceberg storage layers.
- Executes existing reconciliation logic across all 6 stream/table pairs.
- Reports expected unique IDs, ClickHouse counts, Iceberg counts, duplicate counts, missing counts, and discrepancies.
- Fails if missing counts exceed `max_missing_allowed=0`.

### DAG 3: `streamsight_dlq_monitoring` (`0 * * * *`)
- Connects to Kafka and inspects all 3 DLQ topics (`telemetry.logs.dlq`, `telemetry.metrics.dlq`, `telemetry.traces.dlq`).
- Reports message counts and flags non-empty DLQs for investigation.
- **Strictly read-only:** never deletes DLQ messages, resets offsets, or replays messages automatically.

### DAG 4: `streamsight_recovery_workflow` (`schedule=None`, manual only)
- Inspects failed ingestion records from DLQ topics and `idempotency.db` (read-only).
- Classifies retryable vs. permanent failures and produces a structured recovery report.
- Defaults to `dry_run=Param(True)` and gates live raw DLQ replay.
- Preserves existing dual-storage acknowledgement and `AT_LEAST_ONCE` rules.

### DAG 5: `streamsight_backfill_workflow` (`schedule=None`, manual only)
- Accepts configurable `start_date` and `end_date` and validates the requested date range.
- Defaults to `dry_run=Param(True)` (planning-only mode).
- Reports record counts in the requested window without mutating historical data or committing arbitrary Kafka offsets.

---

## 4. Verification Results

### Unit Tests (Host `.venv`)
Command:
```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests/unit -v
```
Result: **54 tests ran in 3.528s — OK (53 passed, 1 skipped)**
- Includes all 6 Day 6 DAG tests in `tests/unit/test_airflow_dags.py`.
- The 1 skipped test is the pre-existing `test_arrow_table_conversion_matches_iceberg_schema` (Windows Application Control blocks host `.venv` `pyarrow.lib` DLL).

### Integration Tests (Host `.venv`, Day 2 & Day 3)
Command:
```powershell
.\.venv\Scripts\python.exe -m unittest tests.integration.test_kafka_pipeline tests.integration.test_flink_pipeline -v
```
Result: **3 tests ran in 3.741s — OK**
- `test_publish_and_consume_all_three_telemetry_types` — ok
- `test_flink_cluster_and_topics_ready` — ok
- `test_flink_processes_valid_and_routes_invalid_to_dlq` — ok
- Day 5 integration tests (`tests/integration/test_reliability_day5.py`) were not re-run on the host because PyArrow is blocked on Windows by Application Control and the suite writes isolated test namespaces to live ClickHouse/MinIO.

### Verified Container Dependency Versions
- `streamsight-airflow-scheduler`: `airflow==2.10.5`, `pyarrow==19.0.1`, `numpy==1.26.4`, `pandas==2.1.4`, `sqlalchemy==1.4.54`
- `streamsight-storage-ingestor`: `pyarrow==27.0.0`, `pyiceberg==0.11.1`

### Live DAG Execution (`airflow dags test`)
- `airflow dags list` discovered all 5 DAGs; `airflow dags list-import-errors` returned `No data found`.
- **DAG 1 (`streamsight_daily_data_quality`):** `state=success` (`exit=0`) — `total_failures=0` (`logs: 100/100`, `metrics: 60/60`, `traces: 100/100`, `log_aggregates: 30/30`, `metric_aggregates: 18/18`, `trace_aggregates: 20/20`).
- **DAG 2 (`streamsight_storage_reconciliation`):** `state=success` (`exit=0`) — `discrepancies=[]`, `max_missing_allowed=0`:
  - `logs`: `expected_unique=96`, `ch=96`, `ice=96`, `ch_dups=61`, `ice_dups=61`, `missing=0`, `is_complete=True`
  - `metrics`: `expected_unique=50`, `ch=50`, `ice=50`, `ch_dups=10`, `ice_dups=10`, `missing=0`, `is_complete=True`
  - `traces`: `expected_unique=86`, `ch=86`, `ice=86`, `ch_dups=37`, `ice_dups=37`, `missing=0`, `is_complete=True`
  - `log_aggregates`: `ch=30`, `ice=30`, `row_diff=0`, `is_complete=True`
  - `metric_aggregates`: `ch=18`, `ice=18`, `row_diff=0`, `is_complete=True`
  - `trace_aggregates`: `ch=20`, `ice=20`, `row_diff=0`, `is_complete=True`
- **DAG 3 (`streamsight_dlq_monitoring`):** `state=success` (`exit=0`) — `read_only=True`, `flagged_topics=["telemetry.logs.dlq=22", "telemetry.metrics.dlq=8", "telemetry.traces.dlq=8"]`.
- **DAG 4 (`streamsight_recovery_workflow`):** `state=success` (`exit=0`) — `dlq_permanent_classified=38`, `dlq_retryable_classified=0`, `idempotency_pending_count=0`, `dry_run=True`, `replayed=0`.
- **DAG 5 (`streamsight_backfill_workflow`):** `state=success` (`exit=0`) — `dry_run=True`, `start_date=2026-12-22`, `end_date=2026-12-22`, `span_days=1`, counts `logs=157, metrics=60, traces=123, log_aggregates=30, metric_aggregates=18, trace_aggregates=20`.

### Container & Service Health
- Airflow Webserver (`http://localhost:8085/health`): `metadatabase: healthy`, `scheduler: healthy`.
- `streamsight-airflow-webserver`, `streamsight-airflow-scheduler`, `streamsight-airflow-postgres`: **healthy**; `streamsight-airflow-init`: `Exited (0)`.
- Existing Day 1–5 services remained running and healthy: `streamsight-kafka`, `streamsight-schema-registry`, `streamsight-flink-jobmanager`, `streamsight-flink-taskmanager`, `streamsight-clickhouse`, `streamsight-minio`, `streamsight-storage-ingestor`.
- Active Flink JobID `50a5f748fd801df3f9349d9150eced67` (`StreamSight-Telemetry-Processor`): **RUNNING**, `529/529` checkpoints completed, `0` failed, `NO_EXCEPTION`.

---

## 5. Known Limitations

- **Recovery & Backfill Safety Gates:** `streamsight_recovery_workflow` blocks automated live raw DLQ replay, and `streamsight_backfill_workflow` operates in planning-only mode (`dry_run=True`) to avoid mutating live Kafka offsets or historical tables.
- **AT_LEAST_ONCE Semantics:** Historical duplicate counts observed in ClickHouse and Iceberg (`logs: 61`, `metrics: 10`, `traces: 37`) originate from earlier Day 3 cancelled Flink job replays / repeated `--seed` runs prior to Day 5.1; both stores maintain 1:1 parity on unique IDs (`missing=0`). Exactly-once delivery is not claimed.
- **Host PyArrow DLL Policy:** Windows Application Control blocks `.venv`'s `pyarrow.lib` DLL on the host; Parquet/Iceberg execution is verified inside the Linux Docker containers.
- **Local SQLite Iceberg Catalog:** Read-only access from Airflow uses a snapshot copy of `catalog.db` + `StaticTable.from_metadata` to respect the single-writer local SQLite catalog design.

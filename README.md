# StreamSight — Real-Time Cloud Observability Data Platform

An end-to-end, production-style Data Engineering observability platform simulating 50 microservices emitting structured **Logs**, **Metrics**, and **Distributed Traces** through Apache Kafka, Apache Flink, ClickHouse, MinIO/Iceberg, Apache Airflow, FastAPI, and Next.js.

## Problem & Engineering Objective

Modern distributed systems generate continuous, heterogeneous telemetry across dozens of services. StreamSight demonstrates how to:
- Ingest high-volume telemetry reliably across decoupled Kafka topics.
- Validate, enrich, route malformed records to Dead Letter Queues (DLQs), and compute event-time windowed aggregations in real time with Apache Flink.
- Persist telemetry into both a **real-time analytical database** (ClickHouse) and a **durable lakehouse** (MinIO + Apache Iceberg v2/Parquet) with explicit `AT_LEAST_ONCE` idempotency.
- Orchestrate scheduled data quality, reconciliation, DLQ monitoring, and dry-run recovery/backfill planning with Apache Airflow.
- Serve analytics safely through a parameterized, read-only FastAPI backend and a dark-mode Next.js observability dashboard.

## Architecture

```mermaid
flowchart LR
    GEN["Python Event Generator\n(50 Microservices)"] --> K["Apache Kafka 7.9.0\n(KRaft) + Schema Registry"]
    K -->|"telemetry.logs\ntelemetry.metrics\ntelemetry.traces"| F["Apache Flink 1.20.1\n(PyFlink)"]
    F -->|"processed.*"| ING["Storage Ingestor\n(Idempotent Dual-Writer)"]
    F -->|"analytics.*_aggregates"| ING
    F -->|"telemetry.*.dlq"| DLQ["DLQ Topics\n(Read-Only Monitoring)"]
    ING -->|"AT_LEAST_ONCE"| CH["ClickHouse 24.8\n(MergeTree)"]
    ING -->|"AT_LEAST_ONCE"| ICE["MinIO + Apache Iceberg v2\n(Parquet Lakehouse)"]
    AF["Apache Airflow 2.10.5\n(LocalExecutor + Postgres 16)"] -.->|"Quality / Reconciliation\nDLQ / Planning"| CH
    AF -.-> ICE
    AF -.-> DLQ
    CH -->|"readonly=1\nParameterized SQL"| API["FastAPI Data Serving\n(Port 8000)"]
    API -->|"HTTP / JSON\nStrict CORS"| UI["Next.js 15 Dashboard\n(Port 3000)"]
```

## Technology Stack

| Layer | Technology |
|---|---|
| Event Generation | Python 3.13, `confluent-kafka` 2.16.2, `python-dotenv` 1.2.4 |
| Event Transport | Apache Kafka 7.9.0 (KRaft), Confluent Schema Registry 7.9.0 |
| Stream Processing | Apache Flink 1.20.1, PyFlink 1.20.1 |
| Real-Time Analytics | ClickHouse 24.8.12.28 (`MergeTree`, `DateTime64(6, 'UTC')`) |
| Historical Lakehouse | MinIO (built from official source), Apache Iceberg v2, PyIceberg 0.11.1, Parquet |
| Reliability | Schema quality rules, retry with backoff/jitter, SQLite idempotency store, DLQ inspection, reconciliation |
| Orchestration | Apache Airflow 2.10.5 (`LocalExecutor`, PostgreSQL 16) |
| Data Serving API | FastAPI 0.115.6, Pydantic v2, Uvicorn 0.34.0, `clickhouse-connect` 1.14.0 |
| Observability UI | Next.js 15.5.31, React 19, TypeScript 5.7, Tailwind CSS 3.4, Recharts 2.15, Lucide Icons |

## Kafka Topics

| Category | Topics |
|---|---|
| Raw Telemetry | `telemetry.logs`, `telemetry.metrics`, `telemetry.traces` |
| Processed Streams | `processed.logs`, `processed.metrics`, `processed.traces` |
| Dead Letter Queues | `telemetry.logs.dlq`, `telemetry.metrics.dlq`, `telemetry.traces.dlq` |
| Windowed Aggregates | `analytics.log_aggregates`, `analytics.metric_aggregates`, `analytics.trace_aggregates` |

## Reliability & Delivery Semantics

- **Delivery guarantee:** `AT_LEAST_ONCE` (this platform intentionally does **not** claim exactly-once delivery).
- **Plain `MergeTree` in ClickHouse:** Duplicate deliveries are preserved visibly rather than silently hidden behind `ReplacingMergeTree`.
- **Idempotent Dual-Storage Ingestor:** Uses a persistent SQLite idempotency store and commits Kafka offsets **only** after both ClickHouse and Iceberg writes succeed.
- **Thread-safe API queries:** `services/api/db.py` maintains thread-local `clickhouse_connect` clients (`threading.local()`) so parallel dashboard requests execute safely without session contention.

## Airflow Orchestration DAGs

| DAG | Schedule | Mode / Safety |
|---|---|---|
| `streamsight_daily_data_quality` | `@daily` | Validates tables and data quality rules |
| `streamsight_storage_reconciliation` | `0 */6 * * *` | Reconciles ClickHouse vs. Iceberg read-only (`StaticTable.from_metadata`) |
| `streamsight_dlq_monitoring` | `0 * * * *` | Strictly read-only DLQ inspection |
| `streamsight_recovery_workflow` | Manual | `dry_run=True` default; blocks unsafe automated raw DLQ replay |
| `streamsight_backfill_workflow` | Manual | `dry_run=True` default; planning-only date range validation |

## FastAPI Endpoints

| Method & Path | Purpose |
|---|---|
| `GET /health` | API status + ClickHouse ping (no secrets exposed) |
| `GET /api/v1/analytics/overview` | Totals, unique IDs, error rate, active services, throughput |
| `GET /api/v1/analytics/services` | Observed service activity, errors, latency, latest event |
| `GET /api/v1/analytics/errors` | Error breakdown by service/level and bucketed trend |
| `GET /api/v1/analytics/latency` | Avg, P50, P95, max span durations per service |
| `GET /api/v1/analytics/timeseries` | Bucketed logs, metrics, traces, and errors |
| `GET /api/v1/logs` | Search, severity, service, sort, pagination |
| `GET /api/v1/metrics` | Metric selector, interval aggregation, paginated table |
| `GET /api/v1/traces` | Trace ID lookup, status/duration filter, pagination |
| `GET /api/v1/pipeline/health` | Honest live probe status for all 7 platform components |
| `GET /api/v1/quality/summary` | Read-only ClickHouse row/unique/duplicate summary |

## Dashboard Sections

1. **Overview** — KPI cards, Events Over Time, Event Distribution, Error Trends, Top Services, recent logs.
2. **Metrics Explorer** — Metric selector, aggregation interval (`1m`–`1d`), multi-series line chart, table.
3. **Logs Explorer** — Full-text search, severity filters, sorting, pagination, expandable structured JSON metadata.
4. **Distributed Tracing** — Exact `trace_id` lookup, status/duration filters, clickable span waterfall.
5. **Services Monitoring** — Observed telemetry activity (explicitly distinguished from live liveness probes).
6. **Pipeline Health** — Live status for Kafka, Schema Registry, Flink, Storage Ingestor (`unknown` when unprobed), ClickHouse, MinIO, Airflow.
7. **Data Quality** — Read-only ClickHouse quality metrics across all 6 tables.

## Local URLs

| Service | URL |
|---|---|
| **Observability Dashboard** | http://localhost:3000 |
| **FastAPI Backend** | http://localhost:8000 |
| **Swagger / OpenAPI Docs** | http://localhost:8000/docs |
| **FastAPI Health Check** | http://localhost:8000/health |
| **Apache Airflow UI** | http://localhost:8085 |
| **Apache Flink Web UI** | http://localhost:8082 |
| **Schema Registry** | http://localhost:8081 |
| **ClickHouse HTTP** | http://localhost:8123 |
| **MinIO Console** | http://localhost:9001 |

## Local Setup

```powershell
# 1. Copy environment template and configure local credentials
Copy-Item .env.example .env

# 2. Start the full local stack
docker compose up -d
```

> Never commit `.env` or put database credentials in `NEXT_PUBLIC_*` environment variables.

## Testing

```powershell
# Host unit tests (Days 2–6; PyArrow test skips on Windows hosts with DLL policy)
.\.venv\Scripts\python.exe -m unittest discover -s tests/unit -v

# Day 2 & Day 3 integration tests (requires running Kafka & Flink)
.\.venv\Scripts\python.exe -m unittest tests.integration.test_kafka_pipeline tests.integration.test_flink_pipeline -v

# Day 7 FastAPI unit tests (inside Linux API container)
docker exec streamsight-api python -m unittest discover -s /tmp -p test_api_day7.py -v
```

## Screenshots

Save genuine local dashboard captures under `docs/screenshots/` (e.g. `overview.png`, `metrics.png`, `logs.png`, `traces.png`, `services.png`, `pipeline-health.png`, `data-quality.png`) by opening `http://localhost:3000` in your browser. No placeholder images are committed as real screenshots.

## Cloud Deployment Architecture (Prepared — Not Deployed)

- **Frontend:** Vercel (`frontend/`, `frontend/vercel.json`, `NEXT_PUBLIC_API_BASE_URL`)
- **Backend:** Render (`render.yaml`, `/health`, strict CORS, read-only ClickHouse)
- **Analytics DB:** ClickHouse Cloud (TLS, read-only least-privilege user)

See [docs/vercel-render-clickhouse-deployment.md](docs/vercel-render-clickhouse-deployment.md) for exact configuration steps.

## Known Limitations

- `streamsight-storage-ingestor` does not expose an HTTP health endpoint; Pipeline Health reports `unknown` alongside the latest ClickHouse `processed_at` timestamp.
- Historical duplicate rows exist in ClickHouse/Iceberg from pre-Day 5.1 `AT_LEAST_ONCE` replays.
- Windows Application Control blocks host `.venv`'s `pyarrow.lib` DLL (`1` skipped unit test on Windows; verified inside Linux Docker containers).
- Local development uses a single-writer SQLite Iceberg catalog (`catalog.db`); Airflow reads it via snapshot copy + `StaticTable.from_metadata`.

## Documentation

- [Day 2: Event Generator](docs/day-2-event-generator.md)
- [Day 3: Flink Stream Processing](docs/day-3-flink-stream-processing.md)
- [Day 4: Storage & Lakehouse](docs/day-4-storage-and-lakehouse.md)
- [Day 5/5.1: Reliability & Data Quality](docs/day-5-reliability-and-data-quality.md)
- [Day 6: Airflow Orchestration](docs/day-6-orchestration-and-workflow-automation.md)
- [Day 7: Data Serving & Dashboard](docs/day-7-data-serving-and-dashboard.md)
- [Final Verification & Stabilization](docs/final-verification-and-stabilization.md)
- [Cloud Deployment Guide (Vercel + Render + ClickHouse Cloud)](docs/vercel-render-clickhouse-deployment.md)
- [Project Completion & Deployment Readiness](docs/project-completion-and-deployment-readiness.md)

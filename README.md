# StreamSight — Real-Time Cloud Observability Data Platform

An end-to-end, production-style Data Engineering observability platform simulating 50 microservices emitting structured **Logs**, **Metrics**, and **Distributed Traces** through Kafka, Apache Flink, ClickHouse, MinIO/Iceberg, Apache Airflow, FastAPI, and Next.js.

## Architecture

```text
50 Simulated Microservices (Python Event Generator)
          │
          ▼
Apache Kafka 7.9.0 (KRaft) + Confluent Schema Registry
  ├── telemetry.logs
  ├── telemetry.metrics
  └── telemetry.traces
          │
          ▼
Apache Flink 1.20.1 / PyFlink Stream Processing
  ├── Validation, Enrichment, Transformations
  ├── Processed Topics: processed.{logs,metrics,traces}
  ├── Dead Letter Queues: telemetry.{logs,metrics,traces}.dlq
  └── Event-Time Windowed Aggregations: analytics.{log,metric,trace}_aggregates
          │
          ▼
Idempotent Dual-Storage Ingestor (AT_LEAST_ONCE, SQLite idempotency tracking)
  ├── ClickHouse 24.8 (Real-Time Analytics Database)
  └── MinIO + Apache Iceberg v2 (Parquet Lakehouse)
          │
          ▼
Apache Airflow 2.10.5 (Scheduled Quality, Reconciliation, DLQ Monitoring, Recovery/Backfill Planning)
          │
          ▼
FastAPI Data Serving Layer (Read-only ClickHouse, Parameterized SQL, Rate Limiting)
          │
          ▼
Next.js 15 + TypeScript + Tailwind CSS + Recharts Dashboard
```

## Technology Stack

| Layer | Technology |
|---|---|
| Event Generation | Python 3.13, `confluent-kafka` 2.16.2 |
| Event Transport | Apache Kafka 7.9.0 (KRaft), Schema Registry 7.9.0 |
| Stream Processing | Apache Flink 1.20.1, PyFlink 1.20.1 |
| Real-Time Storage | ClickHouse 24.8.12.28 |
| Lakehouse | MinIO (built from official source), Apache Iceberg v2, PyIceberg 0.11.1, Parquet |
| Reliability | Data quality contracts, retry with backoff/jitter, idempotency store, DLQ inspection, reconciliation |
| Orchestration | Apache Airflow 2.10.5 (`LocalExecutor`, PostgreSQL 16) |
| Data Serving API | FastAPI 0.115.6, Pydantic v2, Uvicorn, `clickhouse-connect` |
| Observability UI | Next.js 15, React 19, TypeScript, Tailwind CSS, Recharts, Lucide Icons |

## Repository Layout

```text
StreamSight/
├── services/
│   ├── event_generator/     # Day 2: 50-service telemetry producer
│   └── api/                 # Day 7: FastAPI read-only data serving backend
├── streaming/
│   ├── schemas/             # Telemetry dataclass schemas
│   └── jobs/flink/          # Day 3: PyFlink stream processing pipeline
├── storage/                 # Day 4: ClickHouse, Iceberg, dual-storage ingestor
├── reliability/             # Day 5/5.1: Quality, retry, idempotency, DLQ, reconciliation
├── orchestration/airflow/   # Day 6: 5 operational Airflow DAGs
├── frontend/                # Day 7: Next.js observability dashboard
├── infrastructure/          # Dockerfiles for Flink, MinIO, Storage, Airflow, API, Frontend
├── tests/                   # Unit & integration test suites
├── docs/                    # Detailed architecture & daily engineering docs
├── docker-compose.yml       # Full local multi-service stack
└── render.yaml              # Render backend deployment blueprint
```

## Local URLs

| Service | URL |
|---|---|
| **Observability Dashboard** | http://localhost:3000 |
| **FastAPI Data Serving API** | http://localhost:8000 |
| **FastAPI Swagger Docs** | http://localhost:8000/docs |
| **FastAPI Health Check** | http://localhost:8000/health |
| **Apache Airflow UI** | http://localhost:8085 |
| **Apache Flink Web UI** | http://localhost:8082 |
| **Schema Registry** | http://localhost:8081 |
| **ClickHouse HTTP** | http://localhost:8123 |
| **MinIO Console** | http://localhost:9001 |

## Quick Start (Local)

```powershell
# 1. Copy environment template and set local passwords
Copy-Item .env.example .env

# 2. Start the full stack
docker compose up -d

# 3. Run unit tests (host venv)
.\.venv\Scripts\python.exe -m unittest discover -s tests/unit -v
```

## Key Engineering Highlights

- **Real-time streaming & event-time semantics** with Flink watermarks, allowed lateness, and checkpoints.
- **Explicit `AT_LEAST_ONCE` reliability** — plain ClickHouse `MergeTree` tables avoid silently hiding duplicates, paired with persistent idempotency acknowledgements in the storage ingestor.
- **Honest observability** — Pipeline Health reports `unknown` or `unavailable` when probes are unconfigured/unreachable; Services Monitoring distinguishes observed telemetry activity from live liveness checks.
- **Parameterized, read-only serving layer** — FastAPI enforces `readonly=1` in ClickHouse, Pydantic query bounds, strict CORS, and per-IP rate limiting.
- **Cloud deployment ready** — Blueprints prepared for **Vercel** (`frontend/`), **Render** (`render.yaml`), and **ClickHouse Cloud** (TLS + read-only user) without exposing local Docker services.

## Documentation

- [Day 2: Event Generator](docs/day-2-event-generator.md)
- [Day 3: Flink Stream Processing](docs/day-3-flink-stream-processing.md)
- [Day 4: Storage & Lakehouse](docs/day-4-storage-and-lakehouse.md)
- [Day 5/5.1: Reliability & Data Quality](docs/day-5-reliability-and-data-quality.md)
- [Day 6: Airflow Orchestration](docs/day-6-orchestration-and-workflow-automation.md)
- [Day 7: Data Serving & Dashboard](docs/day-7-data-serving-and-dashboard.md)
- [Cloud Deployment Guide (Vercel + Render + ClickHouse Cloud)](docs/vercel-render-clickhouse-deployment.md)

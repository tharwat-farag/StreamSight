# StreamSight – Day 7: Data Serving Layer, Observability Dashboard & Cloud Readiness

## 1. Overview

Day 7 completes the StreamSight platform with:
- **FastAPI Data Serving Backend (`services/api/`):** Read-only, parameterized ClickHouse API on port `8000`.
- **Next.js 15 Observability Dashboard (`frontend/`):** Dark-mode TypeScript + Tailwind CSS + Recharts + Lucide UI on port `3000`.
- **Local Docker Integration:** `streamsight-api` and `streamsight-frontend` added to `docker-compose.yml` without modifying or restarting Days 1–6 services.
- **Cloud Deployment Readiness:** Blueprints and guides prepared for **Vercel** (`frontend/`), **Render** (`render.yaml`), and **ClickHouse Cloud** (`docs/vercel-render-clickhouse-deployment.md`). No paid cloud resources were created.

---

## 2. Local URLs

| Component | URL |
|---|---|
| Observability Dashboard (Next.js) | http://localhost:3000 |
| FastAPI Data Serving API | http://localhost:8000 |
| Swagger / OpenAPI Docs | http://localhost:8000/docs |
| FastAPI Health Endpoint | http://localhost:8000/health |
| Pipeline Health Endpoint | http://localhost:8000/api/v1/pipeline/health |

---

## 3. FastAPI Backend (`services/api/`)

### Stack & Versions
- `fastapi==0.115.6`
- `uvicorn[standard]==0.34.0`
- `pydantic==2.10.6`
- `clickhouse-connect==1.14.0`
- `httpx==0.28.1`
- `python-dotenv==1.2.4`
- Container image: `streamsight-api:1.0.0` (`python:3.12-slim`, non-root `appuser`)

### Implemented Endpoints & Measured Local Latency

Measured locally against ClickHouse `24.8.12.28` (`streamsight` DB, 346 raw telemetry rows + 81 aggregate rows):

| Method & Path | Status | Measured Latency | Purpose |
|---|---:|---:|---|
| `GET /health` | `200` | `210 ms` | API status + ClickHouse ping (no secrets exposed) |
| `GET /api/v1/analytics/overview` | `200` | `184 ms` | Totals, unique IDs, error rate, active services, throughput |
| `GET /api/v1/analytics/services` | `200` | `99 ms` | Per-service counts, errors, latency, latest event |
| `GET /api/v1/analytics/errors` | `200` | `83 ms` | Breakdown by service/level + bucketed error trend |
| `GET /api/v1/analytics/latency` | `200` | `36 ms` | Avg, P50, P95, max span durations per service |
| `GET /api/v1/analytics/timeseries` | `200` | `69 ms` | Bucketed logs, metrics, traces, and errors |
| `GET /api/v1/logs` | `200` | `60 ms` | Search, severity, service, sort, pagination |
| `GET /api/v1/metrics` | `200` | `97 ms` | Metric selector, interval aggregation, event table |
| `GET /api/v1/traces` | `200` | `56 ms` | Trace ID lookup, status, duration, pagination |
| `GET /api/v1/pipeline/health` | `200` | `1356 ms` | Live probes for all 7 platform components |
| `GET /api/v1/quality/summary` | `200` | `126 ms` | Read-only ClickHouse row/unique/duplicate summary |

> These latency numbers reflect a small local development dataset (`346` raw rows) and must **not** be extrapolated as production-scale benchmarks.

### Security & Query Safety
- ClickHouse client initialized with `readonly=1` and `max_execution_time=API_QUERY_TIMEOUT_SECONDS`.
- Strictly parameterized SQL queries (`{param:Type}`) — verified against SQLi payload (`' OR 1=1--` returned `200`, `total=0`).
- Pydantic Literal enums and bounded pagination (`page <= 10000`, `page_size <= 200`, `sort_by` allowlist) — verified `level=BOGUS` and `sort_by=DROP+TABLE` both returned `422`.
- Per-IP sliding-window rate limiter (`API_RATE_LIMIT_PER_MINUTE`, excludes `/health`).
- Strict CORS (`API_CORS_ORIGINS`), structured JSON logging, and sanitized `503` error responses.

---

## 4. Next.js Observability Dashboard (`frontend/`)

### Stack & Versions
- `next@15.5.31` (standalone output, upgraded from `15.1.6` to remediate CVE-2025-66478 and subsequent 15.x advisories)
- `react@19.0.0`, `react-dom@19.0.0`
- `typescript@5.7.3`
- `tailwindcss@3.4.17`
- `recharts@2.15.0`
- `lucide-react@0.469.0`
- Container image: `streamsight-frontend:1.0.0` (`node:20-alpine`, non-root `nextjs`)

### Sections Implemented
1. **Overview:** 7 KPI cards, Events Over Time (`AreaChart`), Event Distribution (`PieChart`), Error Trends (`BarChart`), Top Service Activity (`BarChart`), Recent Log Events table.
2. **Metrics Explorer:** Metric selector, aggregation interval (`1m`/`5m`/`15m`/`1h`/`1d`), multi-series `LineChart` (avg/min/max), paginated observations table.
3. **Logs Explorer:** Full-text search, severity filter, sort controls, pagination, expandable row showing structured JSON metadata and trace correlation IDs.
4. **Distributed Tracing:** Exact `trace_id` lookup, status/duration filters, clickable span rows opening a real-data waterfall view based on stored `duration_ms` and `parent_span_id`.
5. **Services Monitoring:** Per-service volume, errors, error rate, avg/P95 latency, latest event timestamp — explicitly labeled as **observed activity**, not live liveness checks.
6. **Pipeline Health:** Honest status grid for Kafka, Schema Registry, Flink, Storage Ingestor, ClickHouse, MinIO, and Airflow. Unconfigured/unprobed components report `unknown`.
7. **Data Quality:** Read-only ClickHouse row counts, unique `event_id` counts, duplicate rows, and time bounds across all 6 tables.

---

## 5. Verification Results

### Live Data Served (from ClickHouse via FastAPI)
- `total_events`: `346` (`logs`: `159` / `98` unique, `metrics`: `62` / `52` unique, `traces`: `125` / `88` unique)
- `error_count`: `13`, `error_rate`: `0.0458` (`4.58%`)
- `active_services`: `37`
- `log_aggregates`: `35`, `metric_aggregates`: `22`, `trace_aggregates`: `24`
- Note: Counts increased from Day 6's `157/60/123` to `159/62/125` after the Day 2 & Day 3 integration tests flowed live through **Kafka → Flink → Storage Ingestor → ClickHouse → FastAPI**.

### Tests Executed
1. **Day 7 FastAPI Unit Tests** (`tests/unit/test_api_day7.py` inside `streamsight-api`): **7 run, 7 passed, 0 failed** (`0.434s`).
2. **Existing Host Unit Tests** (Days 2–6): **54 run, 53 passed, 0 failed, 1 skipped** (`0.909s`; skip reason: Windows Application Control blocks host `.venv` `pyarrow.lib` DLL).
3. **Day 2 & Day 3 Integration Tests** (earlier in session): **3 run, 3 passed, 0 failed**.
4. **Next.js Production Build** (inside `streamsight-frontend` Docker build): `next build` **succeeded** including TypeScript type-checking and ESLint (`Route / 123 kB`, `First Load JS 228 kB`).
5. **Docker Compose Health:** All **12 containers** running (`api`, `frontend`, `airflow-webserver`, `airflow-scheduler`, `airflow-postgres`, `storage-ingestor`, `clickhouse`, `minio`, `flink-jobmanager`, `flink-taskmanager`, `schema-registry`, `kafka`).
6. **Active Flink Job:** `50a5f748fd801df3f9349d9150eced67` (`StreamSight-Telemetry-Processor`) — **RUNNING**, `684/684` checkpoints completed, `0` failed.

---

## 6. Cloud Deployment Status

| Target | Readiness | Actual Deployment |
|---|---|---|
| Vercel (`frontend/`) | Ready (`frontend/vercel.json`, `NEXT_PUBLIC_API_BASE_URL`) | **Not deployed** (pending user approval) |
| Render (`render.yaml`) | Ready (`render.yaml`, `/health`, strict CORS, TLS support) | **Not deployed** (pending user approval) |
| ClickHouse Cloud | Documented (`docs/vercel-render-clickhouse-deployment.md`) | **Not provisioned** (pending user approval) |

---

## 7. Known Limitations & Notes

- **Next.js Security Hardening:** Upgraded from `15.1.6` to `15.5.31` (0 critical advisories remaining). One transitive high-severity advisory (`postcss <=8.5.22` bundled inside Next 15.5.31) remains; fixing it requires the major breaking upgrade to `next@16.5.3`.
- **Recharts v2 Deprecation Notice:** `recharts@2.15.0` builds cleanly; consider migrating to Recharts v3 in future maintenance.
- **Storage Ingestor Health Probe:** `streamsight-storage-ingestor` does not expose an HTTP health endpoint, so `/api/v1/pipeline/health` honestly reports `unknown` alongside the latest ClickHouse `processed_at` timestamp.
- **Duplicate Rows:** ClickHouse `total_duplicate_rows=108` (`logs: 61`, `metrics: 10`, `traces: 37`) reflects historical `AT_LEAST_ONCE` replays prior to Day 5.1; `MergeTree` preserves visibility rather than hiding duplicates.
- **Portfolio Screenshots:** Automated browser screenshots were not captured during this session. To capture manually, open `http://localhost:3000` and save screenshots of Overview, Metrics, Logs, Traces, Services, Pipeline Health, and Data Quality under `docs/screenshots/`.

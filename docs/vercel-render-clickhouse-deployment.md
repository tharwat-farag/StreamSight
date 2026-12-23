# StreamSight — Cloud Deployment Guide (Vercel + Render + ClickHouse Cloud)

> **Status:** Deployment **prepared, NOT yet deployed**. No paid cloud resources have been created, no external data has been migrated, and local Docker services are not exposed to the public internet.

---

## 1. Target Cloud Architecture

```text
GitHub (Source Control)
   ├── frontend/  ──────────────► Vercel (Next.js 15 Dashboard)
   │                                  │ HTTPS (NEXT_PUBLIC_API_BASE_URL)
   │                                  ▼
   └── services/api/  ──────────► Render (FastAPI Web Service)
                                      │ TLS (port 8443, read-only user)
                                      ▼
                                  ClickHouse Cloud (Analytics DB)

Existing Streaming Platform (remains self-hosted / dedicated infra):
   Kafka (KRaft) → Apache Flink 1.20.1 → Storage Ingestor → ClickHouse + MinIO/Iceberg
   Apache Airflow 2.10.5 (Scheduled quality, reconciliation, DLQ monitoring, recovery/backfill planning)
```

**Architectural boundary:**
- FastAPI on Render is strictly **read-oriented** (no Kafka consumers, no Flink jobs).
- Next.js on Vercel never connects directly to ClickHouse and never holds backend credentials.

---

## 2. ClickHouse Cloud Setup (Read-Only Least Privilege)

1. Provision a ClickHouse Cloud service in your chosen region (requires explicit approval / account).
2. Create the `streamsight` database and apply the 6 table DDLs from `storage/clickhouse/schema.py`.
3. Create a **read-only** application user for FastAPI:
   ```sql
   CREATE USER streamsight_reader IDENTIFIED BY '<strong-random-password>';
   ALTER USER streamsight_reader SETTINGS readonly = 1;
   GRANT SELECT ON streamsight.* TO streamsight_reader;
   ```
4. Enable **TLS** (`CLICKHOUSE_SECURE=true`, `CLICKHOUSE_PORT=8443`).
5. Restrict IP allowlist / network access rules where supported.
6. Never share admin credentials with Render or Vercel.

---

## 3. Data Migration Strategy

Because the local Docker ClickHouse instance is **not** publicly reachable from Render or Vercel, choose one of these safe approaches when ready:

1. **Recommended for Portfolio Demo — Sanitized Historical Export/Import:**
   - Export ClickHouse tables as Parquet/CSV via `clickhouse-client --query "SELECT * FROM streamsight.logs FORMAT Parquet" > logs.parquet`.
   - Load into ClickHouse Cloud over TLS (`clickhouse-client --secure --query "INSERT INTO streamsight.logs FORMAT Parquet" < logs.parquet`).
   - Verify row counts and unique `event_id` counts match.
2. **Ongoing Sync (Production Path):**
   - Run a dedicated storage ingestion/replication worker (not Render web service) writing to ClickHouse Cloud over TLS with `AT_LEAST_ONCE` idempotency.
3. **Avoid:** Do **not** expose local Docker port `8123` / `9000` publicly or use unsafe ad-hoc tunnels for production.

---

## 4. Render Backend Deployment (`render.yaml`)

1. Connect the GitHub repository to Render.
2. Render automatically detects `render.yaml`:
   - **Runtime:** Python
   - **Build Command:** `pip install -r services/api/requirements.txt`
   - **Start Command:** `uvicorn services.api.main:app --host 0.0.0.0 --port $PORT`
   - **Health Check Path:** `/health`
3. Configure secret environment variables in Render Dashboard:
   | Variable | Example / Value | Notes |
   |---|---|---|
   | `API_ENV` | `production` | |
   | `API_CORS_ORIGINS` | `https://your-app.vercel.app` | Exact Vercel origin(s), comma-separated |
   | `CLICKHOUSE_HOST` | `<id>.clickhouse.cloud` | From ClickHouse Cloud |
   | `CLICKHOUSE_PORT` | `8443` | HTTPS native/HTTP port |
   | `CLICKHOUSE_DATABASE` | `streamsight` | |
   | `CLICKHOUSE_USER` | `streamsight_reader` | Read-only user |
   | `CLICKHOUSE_PASSWORD` | `<secret>` | Stored as Render secret |
   | `CLICKHOUSE_SECURE` | `true` | TLS required |
4. Probe URLs (`KAFKA_BOOTSTRAP_SERVERS`, `FLINK_JOBMANAGER_URL`, `AIRFLOW_HEALTH_URL`, `MINIO_HEALTH_URL`, `SCHEMA_REGISTRY_URL`) should be left unset on Render so `/api/v1/pipeline/health` honestly reports `unknown` instead of false errors.

---

## 5. Vercel Frontend Deployment (`frontend/`)

1. Import the GitHub repository in Vercel.
2. Set **Root Directory** to `frontend`.
3. Vercel detects Next.js (`frontend/vercel.json`):
   - **Install Command:** `npm install`
   - **Build Command:** `npm run build`
4. Set environment variable (for both Preview and Production):
   - `NEXT_PUBLIC_API_BASE_URL` = `https://<your-render-service>.onrender.com`
5. Never place database credentials or secret keys in any `NEXT_PUBLIC_*` variable.
6. After Vercel assigns your production URL, add that exact origin to `API_CORS_ORIGINS` on Render and redeploy.

---

## 6. Security Checklist

- [ ] Read-only ClickHouse user (`readonly = 1`, `SELECT` only).
- [ ] TLS enabled between Render and ClickHouse Cloud (`CLICKHOUSE_SECURE=true`).
- [ ] Strict `API_CORS_ORIGINS` (no wildcard `*`).
- [ ] Per-IP sliding-window rate limiting enabled in FastAPI.
- [ ] Parameterized ClickHouse SQL queries only (no string interpolation of user input).
- [ ] Secrets stored only in Render / platform secret managers, never committed to Git.
- [ ] Zero backend secrets exposed in browser bundles.

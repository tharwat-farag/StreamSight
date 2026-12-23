# StreamSight — Public Demo Deployment Guide (Vercel + Render Free + Static Snapshot)

> **Zero-cost portfolio deployment.** Tinybird and ClickHouse Cloud are **not** required for the public demo. Local ClickHouse, Kafka, Flink, Airflow, MinIO, and Iceberg remain untouched on your development machine.

---

## 1. Architecture

```text
Local Development (UNCHANGED):
  Event Generator → Kafka → Flink 1.20.1 → Storage Ingestor → ClickHouse + MinIO/Iceberg + Airflow

One-Time Read-Only Export:
  Local ClickHouse (427 rows) ──► services/api/demo_data/*.json.gz (19.4 KB)

Public Demo (Free Tier):
  Vercel (Next.js Dashboard: https://stream-sight.vercel.app)
       │ HTTPS (NEXT_PUBLIC_API_BASE_URL)
       ▼
  Render Free (FastAPI: DATA_SOURCE_MODE=demo, reads demo_data/*.json.gz)
```

- **Local mode (`DATA_SOURCE_MODE=clickhouse`, default):** Uses `ClickHouseClientManager` + `TelemetryRepository` exactly as before.
- **Demo mode (`DATA_SOURCE_MODE=demo`):** Loads compressed NDJSON snapshots into memory via `DemoTelemetryRepository`. Makes **zero** ClickHouse, Kafka, Flink, Airflow, or MinIO connections.

---

## 2. Exported Demo Snapshot (`services/api/demo_data/`)

Exported read-only from local ClickHouse (`streamsight` database) as UTF-8 gzipped NDJSON (`FORMAT JSONEachRow`):

| Table | File | Rows | Compressed Size |
|---|---|---:|---:|
| `logs` | `logs.json.gz` | 159 | 8,157 bytes |
| `metrics` | `metrics.json.gz` | 62 | 3,310 bytes |
| `traces` | `traces.json.gz` | 125 | 6,175 bytes |
| `log_aggregates` | `log_aggregates.json.gz` | 35 | 489 bytes |
| `metric_aggregates` | `metric_aggregates.json.gz` | 22 | 667 bytes |
| `trace_aggregates` | `trace_aggregates.json.gz` | 24 | 622 bytes |
| **Total** | **6 files + `manifest.json`** | **427** | **19,420 bytes (~19 KB)** |

- **Secret scan:** `0` matches for credentials, tokens, private keys, or PII.
- **Source tables:** Unmodified.

---

## 3. Environment Variables

### Render Free (`render.yaml`)
| Variable | Value |
|---|---|
| `PYTHON_VERSION` | `3.12.16` |
| `API_ENV` | `production` |
| `DATA_SOURCE_MODE` | `demo` |
| `API_LOG_LEVEL` | `INFO` |
| `API_QUERY_TIMEOUT_SECONDS` | `15` |
| `API_RATE_LIMIT_PER_MINUTE` | `180` |
| `API_CORS_ORIGINS` | `https://stream-sight.vercel.app` |

> No ClickHouse credentials or local Docker hostnames are required in `demo` mode.

### Vercel (`frontend/`)
| Variable | Value |
|---|---|
| `NEXT_PUBLIC_API_BASE_URL` | `https://<your-render-service>.onrender.com` |

---

## 4. Deployment Procedure (After Commit & Push Approval)

1. Commit and push these changes to GitHub (`main`).
2. **Render:** Connect `https://github.com/tharwat-farag/StreamSight` using **Blueprint** (`render.yaml`) on the **Free** plan. Wait for deploy and copy your Render HTTPS URL (e.g. `https://streamsight-api.onrender.com`).
3. Verify Render `GET /health` returns:
   - `status: "ok"`
   - `api_status: "ok"`
   - `clickhouse_status: "unavailable"` (honest in demo mode)
4. **Vercel:** In project settings for `https://stream-sight.vercel.app`, set `Root Directory = frontend`, add `NEXT_PUBLIC_API_BASE_URL = https://<your-render-service>.onrender.com`, and redeploy.
5. Verify all 7 dashboard sections load live snapshot data with zero console/CORS errors.

---

## 5. Known Limitations

- **Static snapshot, not live streaming:** Data represents the exported point-in-time snapshot from local ClickHouse (`427` rows).
- **Pipeline Health in demo mode:** Honestly reports `unknown` (`partial / unknown` overall) for all 7 components because local Kafka/Flink/Airflow/ClickHouse/MinIO are not connected.
- **Render Free cold starts:** Spins down after 15 minutes of inactivity (~1 minute wake time on first request).

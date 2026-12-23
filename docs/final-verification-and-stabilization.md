# StreamSight — Final Verification & Stabilization Report

## 1. Original Problem & Root Cause

After Day 7 deployment, opening `http://localhost:3000` displayed:

`Unable to load data – Failed to fetch`

**Confirmed root cause:**
- `services/api/db.py` (`ClickHouseClientManager`) shared a **single** synchronous `clickhouse_connect` client across FastAPI worker threads.
- When the Overview page issued 6 simultaneous requests (`services` + 5 parallel `Promise.all` requests), `clickhouse_connect` raised:
  ```text
  clickhouse_connect.driver.exceptions.ProgrammingError: Attempt to execute concurrent queries within the same session. Please use a separate client instance per thread/process.
  ```
- Unhandled `503` responses bypassed `CORSMiddleware` and omitted `Access-Control-Allow-Origin`, causing the browser to report `Failed to fetch`.

---

## 2. Technical Fix

- **File modified:** `services/api/db.py` (`+24 / -9`)
- **Commit:** `9f68704` — `Fix concurrent ClickHouse API queries with thread-local clients`
- **Change:** Replaced the single shared `self._client` with thread-local clients via `threading.local()`, tracked in a lock-protected list so `close()` cleanly shuts down every thread's client.
- **Service restarted:** Only `streamsight-api` (`docker compose up -d --build --no-deps api`).

---

## 3. Verification Summary Table

| Check | Result | Evidence / Notes |
|---|---|---|
| Overview API + data | **Passed** | `346` total (`159` logs, `62` metrics, `125` traces, `37` services, `4.58%` error rate); UI visually confirmed by user previously |
| Metrics Explorer API | **Passed** | `44` series points, `5` paged events, `6` available metrics; visual click-through requires manual browser confirmation |
| Logs Explorer API | **Passed** | `level=INFO` returned `109` rows, `has_metadata=True`; visual click-through requires manual browser confirmation |
| Distributed Tracing API | **Passed** | `status=OK` returned `113` spans, `waterfall_supported=True`; visual waterfall click-through requires manual browser confirmation |
| Services Monitoring API | **Passed** | `37` observed services, `status_note=observed_activity_only`; visual check requires manual browser confirmation |
| Pipeline Health API | **Passed** | `overall_status=healthy` (6 healthy; `Storage Ingestor=unknown` honestly reported) |
| Data Quality API | **Passed** | `6` tables, `total_duplicate_rows=108` matching ClickHouse |
| 22-way Concurrent API Test | **Passed** | `22/22` returned `200 OK`, valid JSON, and `Access-Control-Allow-Origin: http://localhost:3000` |
| Unauthorized CORS Origin | **Passed** | `https://evil.example.com` received `Access-Control-Allow-Origin: None` |
| Validation & SQLi Protection | **Passed** | Invalid `level`/`sort_by`/`page`/`interval`/`status` all returned `422`; SQLi payload returned `200 total=0` |
| API Logs Concurrent Errors | **Passed** | Zero `ProgrammingError` or concurrent-session messages |
| Day 7 API Unit Tests | **Passed** | `7/7` passed (`0.361s`) inside `streamsight-api` |
| Existing Unit Tests (Days 2–6) | **Passed (1 Skipped)** | `54` run, `53` passed, `0` failed, `1` skipped (`0.947s`; Windows Application Control blocks host `.venv` `pyarrow.lib`) |
| Frontend HTTP & Build | **Passed** | `http://localhost:3000` HTTP `200` (`13,314` bytes); production build unchanged from Day 7 commit `4037f96` |
| Automated Browser Click-Through | **Not tested** | `chrome_devtools` MCP server unavailable in this environment |

---

## 4. Pipeline & Data Preservation

- **All 12 containers running & healthy:** `streamsight-api`, `streamsight-frontend`, `streamsight-airflow-webserver`, `streamsight-airflow-scheduler`, `streamsight-airflow-postgres`, `streamsight-storage-ingestor`, `streamsight-clickhouse`, `streamsight-minio`, `streamsight-flink-jobmanager`, `streamsight-flink-taskmanager`, `streamsight-schema-registry`, `streamsight-kafka`.
- **Active Flink job:** `50a5f748fd801df3f9349d9150eced67` — `RUNNING`, checkpoints **`730/730` completed, `0` failed**.
- **Airflow health:** `metadatabase: healthy`, `scheduler: healthy`.
- **ClickHouse row counts (unchanged):**
  - `logs`: `159`
  - `metrics`: `62`
  - `traces`: `125`
  - `log_aggregates`: `35`
  - `metric_aggregates`: `22`
  - `trace_aggregates`: `24`

---

## 5. Known Limitations

- **Manual browser confirmation:** Automated clicking across all 7 UI tabs was not executed because the `chrome_devtools` MCP server is not connected in this environment.
- **Storage Ingestor probe:** No dedicated HTTP health endpoint exists; Pipeline Health honestly reports `unknown`.
- **Host PyArrow DLL policy:** Windows Application Control blocks `.venv`'s `pyarrow.lib` DLL (`1` skipped unit test).
- **Next.js advisory:** `next@15.1.6` has an upstream security advisory (`CVE-2025-66478`); upgrade before any public cloud deployment.

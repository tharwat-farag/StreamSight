# StreamSight – Day 3: Real-Time Stream Processing with Apache Flink

This document captures the Day 3 Apache Flink stream processing implementation for **StreamSight – Real-Time Cloud Observability Data Platform**, built on top of the Day 1 Kafka/Schema Registry infrastructure and Day 2 telemetry event generator (baseline commit `1faee06`).

---

## 1. Architecture & Data Flow

```text
50 Simulated Microservices (Day 2 Event Generator)
                      |
                      v
          Raw Kafka Topics (3 partitions, rf=1)
  telemetry.logs | telemetry.metrics | telemetry.traces
                      |
                      v
        Apache Flink 1.20.1 / PyFlink 1.20.1
         (StreamSight-Telemetry-Processor)
                      |
                      v
       Parse & Schema Validation (validators.py)
            /                        \
        [Invalid]                  [Valid]
          /                            \
         v                              v
   Dead-Letter Topics         Transform (transformations.py)
   - telemetry.logs.dlq                 |
   - telemetry.metrics.dlq              v
   - telemetry.traces.dlq     Enrich (enrichments.py / ServiceRegistry)
                                 /            \
                                v              v
                     Processed Topics      Event-Time 1m Tumbling Windows
                     - processed.logs      (watermarks + allowed lateness)
                     - processed.metrics               |
                     - processed.traces                v
                                           Analytics Aggregate Topics
                                           - analytics.log_aggregates
                                           - analytics.metric_aggregates
                                           - analytics.trace_aggregates
```

Raw topics remain untouched by Flink and serve as the immutable source stream.

---

## 2. Flink 1.20.1 & PyFlink Compatibility Setup

### Image & Connector Versions

Defined in [infrastructure/flink/Dockerfile](file:///C:/Users/Admin/Downloads/StreamSight/infrastructure/flink/Dockerfile):

| Component | Version / Artifact |
|---|---|
| Base Image | `flink:1.20.1-scala_2.12-java17` |
| Python Runtime (container) | Python `3.10` (Ubuntu 22.04) |
| PyFlink Package | `apache-flink==1.20.1` |
| Kafka Connector JAR | `flink-sql-connector-kafka-3.4.0-1.20.jar` (in `/opt/flink/lib/`) |
| Built Local Image | `streamsight-flink:1.20.1-py310` |
| Host Python (Windows `.venv`) | Python `3.13.17` (runs generator & tests; not PyFlink) |

> **Compatibility note:** PyFlink `1.20.1` does not support Python `3.13` on Windows, so Flink executes inside Docker on Python `3.10` with the matching `apache-flink==1.20.1` and shaded Kafka connector JAR `3.4.0-1.20`.

### Docker Compose Services

Extended [docker-compose.yml](file:///C:/Users/Admin/Downloads/StreamSight/docker-compose.yml) without modifying Kafka or Schema Registry:

| Service / Container | Ports | Memory / Slots | Key Config |
|---|---|---|---|
| `streamsight-flink-jobmanager` | `8082:8081` (Web UI & REST) | `1024m` | Healthcheck on `http://localhost:8081/overview` |
| `streamsight-flink-taskmanager` | `6123/tcp`, `8081/tcp` (internal) | `1728m`, `4` task slots | Connects to `jobmanager.rpc.address: flink-jobmanager` |

Both services mount `./streaming` and `./services` read-only at `/opt/flink/usrlib/` (`PYTHONPATH=/opt/flink/usrlib`) and share the named volume `flink_checkpoints` at `/tmp/flink-checkpoints`.

---

## 3. Flink Project Structure

```text
streaming/jobs/
├── __init__.py
└── flink/
    ├── __init__.py
    ├── config.py           # Immutable FlinkJobConfig & validation
    ├── kafka_sources.py    # KafkaSource builder (kafka:9092)
    ├── kafka_sinks.py      # KafkaSink builder (AT_LEAST_ONCE)
    ├── validators.py       # Strict JSON/schema validation + DLQ record builder
    ├── transformations.py  # Field normalization & processing metadata
    ├── enrichments.py      # Deterministic ServiceRegistry enrichment
    ├── aggregations.py     # Log, metric, and trace window aggregations
    ├── telemetry_job.py    # Main PyFlink DataStream job entrypoint
    └── README.md
```

---

## 4. Kafka Source, Sink, and Topic Topology

All 12 topics use `3` partitions and replication factor `1` (local single-broker KRaft cluster).

| Category | Topics | Notes |
|---|---|---|
| Raw Inputs | `telemetry.logs`, `telemetry.metrics`, `telemetry.traces` | Day 1 topics; traces keyed by `trace_id` (Pre-Day 3 fix) |
| Processed Outputs | `processed.logs`, `processed.metrics`, `processed.traces` | Normalized & enriched UTF-8 JSON |
| Dead-Letter Queues | `telemetry.logs.dlq`, `telemetry.metrics.dlq`, `telemetry.traces.dlq` | Malformed / schema-invalid payloads with error context |
| Aggregates | `analytics.log_aggregates`, `analytics.metric_aggregates`, `analytics.trace_aggregates` | 1-minute tumbling event-time windows |

- **Source config** (`kafka_sources.py`): internal broker `kafka:9092`, dedicated consumer group prefix `streamsight-flink-dev-v1` (`-logs`, `-metrics`, `-traces`), explicit `FLINK_OFFSET_INIT` (`latest` by default to avoid replaying legacy Day 1 records).
- **Sink config** (`kafka_sinks.py`): `SimpleStringSchema` UTF-8 JSON, `DeliveryGuarantee.AT_LEAST_ONCE`.

---

## 5. Processing Layers

### Validation & DLQ (`validators.py`)
- Reuses `streaming.schemas` (`LogEvent`, `MetricEvent`, `TraceEvent`).
- Rejects empty payloads, malformed JSON, missing required fields, naive/non-UTC timestamps, invalid enums, and negative/non-finite numeric values.
- Routes invalid records to the matching `*.dlq` topic via `build_dlq_record()`:
  - `event_id` (when parseable, else `null`), `event_type`, `source_topic`, `error_reason`, `failed_at` (UTC ISO-8601), `raw_payload`.

### Transformations (`transformations.py`)
- Preserves original `event_id` and original event-time `timestamp` (normalized to UTC ISO-8601).
- Normalizes service names (lowercase/trimmed), log levels (uppercase), metric units (lowercase), trace IDs/span IDs (lowercase), trace status (uppercase), and `duration_ms` (rounded to 2 decimals).
- Attaches `processed_at` (UTC), `processing_stage`, and `source_topic`.

### Enrichment (`enrichments.py`)
- Builds a deterministic metadata map directly from `services.event_generator.service_registry.ServiceRegistry` (no duplicate registry).
- Known services receive `service_metadata` (`service_id`, `environment`, `region`, `service_version`) and `enrichment_status: "matched"`.
- Unknown services never crash the job; they receive `"unknown"` fallback metadata and `enrichment_status: "unknown_service"`.

### Windowed Aggregations (`aggregations.py`)
- **Logs (`aggregate_logs`)**: keyed by `service_name`; computes `total_count`, `error_count` (`ERROR` + `CRITICAL`), and `counts_by_level`.
- **Metrics (`aggregate_metrics`)**: keyed by `(service_name, metric_name, metric_type)`; computes `observation_count`, `min_value`, `max_value`.
  - `Gauge` / `Histogram`: computes `avg_value`, sets `counter_delta: null`.
  - `Counter`: sets `avg_value: null` (avoids meaningless averages) and computes `counter_delta` (`max - min`).
- **Traces (`aggregate_traces`)**: keyed by `service_name`; reports `unique_trace_count`, `span_count`, `root_span_count`, `error_span_count`, `avg_span_duration_ms`, and `max_span_duration_ms` separately so spans are never confused with complete end-to-end traces.

---

## 6. Watermarks & Checkpointing Configuration

Defaults in [config.py](file:///C:/Users/Admin/Downloads/StreamSight/streaming/jobs/flink/config.py) and [telemetry_job.py](file:///C:/Users/Admin/Downloads/StreamSight/streaming/jobs/flink/telemetry_job.py):

| Setting | Value | Purpose |
|---|---|---|
| Window type / size | Tumbling event-time, `60s` | `TumblingEventTimeWindows.of(Time.seconds(60))` |
| Out-of-orderness bound | `10s` | `WatermarkStrategy.for_bounded_out_of_orderness` |
| Source idleness timeout | `5s` | Prevents idle partitions from stalling watermarks |
| Allowed lateness | `15s` (`15000` ms `int`) | Retains window state briefly for late arrivals |
| Checkpointing mode | `AT_LEAST_ONCE` | Matches `KafkaSink` delivery guarantee |
| Checkpoint interval | `10,000 ms` (`10s`) | Min pause `2,000 ms`, timeout `30,000 ms` |
| State backend / storage | `hashmap` / `file:///tmp/flink-checkpoints` | Local Docker named volume `flink_checkpoints` |

### PyFlink 1.20.1 Runtime Pitfalls Resolved
1. **`allowed_lateness()` parameter type**: PyFlink `1.20.1`'s `window_operator.py` adds `window.max_timestamp() + self.allowed_lateness`; passing a `Time` object raises `TypeError`. It must receive integer milliseconds (`int`).
2. **`with_idleness()` call order**: In PyFlink `1.20.1`, `WatermarkStrategy.with_idleness()` returns a new wrapper object that drops any previously attached Python `_timestamp_assigner`. `with_idleness()` must be called **before** `with_timestamp_assigner()`.
3. **Self-contained timestamp assigner imports**: `_EventTimestampAssigner.extract_timestamp` imports `json`/`datetime`/`timezone` locally without a silent exception fallback.

---

## 7. Verified Runtime & Test Results

### Active Flink Job Verification
- **JobID:** `50a5f748fd801df3f9349d9150eced67`
- **Job Name:** `StreamSight-Telemetry-Processor`
- **State:** `RUNNING` (`6/6` subtasks running, `NO EXCEPTION`)
- **Record conservation (verified via Flink REST vertex metrics):**
  - Logs: `Source=23` → `valid=21` + `dlq=2` → `aggregate-logs-1m: 21 in / 19 out`
  - Metrics: `Source=11` → `valid=10` + `dlq=1` → `aggregate-metrics-1m: 10 in / 8 out`
  - Traces: `Source=19` → `valid=18` + `dlq=1` → `aggregate-traces-1m: 18 in / 11 out`
- **Watermark advancement:** `1797978318853` (`2026-12-22T22:25:18.853+00:00`) → `1797978548820`/`1797978548821` (`2026-12-22T22:29:08.820+00:00`), closing the `22:25:00`–`22:26:00` windows cleanly across all three aggregate topics.
- **Checkpoints:** `61/61 COMPLETED`, `0 FAILED`, `0 restored`, latest `chk-61` (`27,364 bytes`, `24 ms` end-to-end duration, `6/6` subtasks acknowledged).
- **DLQ payload schema check:** `telemetry.logs.dlq` (`18`), `telemetry.metrics.dlq` (`8`), `telemetry.traces.dlq` (`8`) — all passed required-field validation.

### Verified Aggregate Samples (`2026-12-22T22:25:00+00:00` → `22:26:00+00:00`)
- `analytics.log_aggregates`: `{"window_start": "2026-12-22T22:25:00+00:00", "window_end": "2026-12-22T22:26:00+00:00", "service_name": "api-gateway", "total_count": 1, "error_count": 0, "counts_by_level": {"INFO": 1}}`
- `analytics.metric_aggregates`: `{"window_start": "2026-12-22T22:25:00+00:00", "window_end": "2026-12-22T22:26:00+00:00", "service_name": "api-gateway", "metric_name": "error_rate_percent", "metric_type": "Gauge", "unit": "percent", "observation_count": 1, "min_value": 4.45, "max_value": 4.45, "avg_value": 4.45, "counter_delta": null}`
- `analytics.trace_aggregates`: `{"window_start": "2026-12-22T22:25:00+00:00", "window_end": "2026-12-22T22:26:00+00:00", "service_name": "api-gateway", "unique_trace_count": 1, "span_count": 1, "root_span_count": 1, "error_span_count": 0, "avg_span_duration_ms": 260.78, "max_span_duration_ms": 260.78, "aggregation_scope": "service_window_span_and_trace_summary"}`

### Automated Test Results
- Unit tests (`tests/unit`): **33/33 passed** (exit `0`).
- Integration tests (`tests/integration`): **3/3 passed** (exit `0`).

*(Re-verified after removing the unused `_parse_event_time_ms` helper from `telemetry_job.py`.)*

---

## 8. Exact Windows PowerShell Commands

All commands run from `C:\Users\Admin\Downloads\StreamSight`.

### Setup & Start Flink Services
```powershell
$env:PATH = "C:\Program Files\Docker\Docker\resources\bin;" + $env:PATH

# Validate Compose configuration
docker compose -f docker-compose.yml config --quiet

# Build Flink PyFlink image (first time only)
docker compose -f docker-compose.yml build flink-jobmanager

# Start JobManager & TaskManager without recreating Kafka/Schema Registry
docker compose -f docker-compose.yml up -d --no-recreate --no-deps flink-jobmanager flink-taskmanager

# Fix checkpoint volume ownership on a fresh volume (if needed)
docker exec -u 0 streamsight-flink-jobmanager chown -R flink:flink /tmp/flink-checkpoints
```

### Submit & Manage the Flink Job
```powershell
$env:PATH = "C:\Program Files\Docker\Docker\resources\bin;" + $env:PATH

# Submit job detached
docker exec streamsight-flink-jobmanager `
  flink run -d -py /opt/flink/usrlib/streaming/jobs/flink/telemetry_job.py

# List running/historical jobs
Invoke-RestMethod -Uri "http://localhost:8082/jobs/overview" | ConvertTo-Json -Depth 5

# Cancel a specific job
docker exec streamsight-flink-jobmanager flink cancel <JOB_ID>
```

### Monitor Flink Cluster, Watermarks, Exceptions & Checkpoints
```powershell
# Cluster overview (Web UI also at http://localhost:8082)
Invoke-RestMethod -Uri "http://localhost:8082/overview" | ConvertTo-Json -Compress

# Job exceptions & checkpoints
$jid = "50a5f748fd801df3f9349d9150eced67"
Invoke-RestMethod -Uri "http://localhost:8082/jobs/$jid/exceptions" | Select-Object root-exception
(Invoke-RestMethod -Uri "http://localhost:8082/jobs/$jid/checkpoints").counts | ConvertTo-Json -Compress
```

### Run Generator & Verification Tests
```powershell
# Bounded Day 2 generator run (feeds live Flink job)
.\.venv\Scripts\python.exe -m services.event_generator.main --max-events 40 --seed 2026

# Unit tests (no Docker/Kafka required)
.\.venv\Scripts\python.exe -m unittest discover -s tests/unit -v

# Integration tests (requires Kafka on 29092 & Flink on 8082)
.\.venv\Scripts\python.exe -m unittest discover -s tests/integration -v
```

### Inspect Topic Message Counts (Read-Only)
```powershell
$code = @'
from confluent_kafka import Consumer, TopicPartition
topics = (
    "telemetry.logs", "telemetry.metrics", "telemetry.traces",
    "processed.logs", "processed.metrics", "processed.traces",
    "telemetry.logs.dlq", "telemetry.metrics.dlq", "telemetry.traces.dlq",
    "analytics.log_aggregates", "analytics.metric_aggregates", "analytics.trace_aggregates",
)
c = Consumer({"bootstrap.servers": "localhost:29092", "group.id": "ro-counts"})
for t in topics:
    total = sum(
        (lambda lh: lh[1] - lh[0])(c.get_watermark_offsets(TopicPartition(t, p), timeout=5.0))
        for p in range(3)
    )
    print(f"{t}: total={total}")
c.close()
'@
$code | .\.venv\Scripts\python.exe -
```

---

## 9. Known Limitations

1. **`AT_LEAST_ONCE` delivery semantics**: Both Flink checkpointing (`CheckpointingMode.AT_LEAST_ONCE`) and `KafkaSink` (`DeliveryGuarantee.AT_LEAST_ONCE`) are configured for at-least-once delivery. Exactly-once is intentionally not claimed until transactional Kafka producers, `read_committed` consumers, and durable remote checkpoint storage (e.g., object storage) are configured.
2. **Fresh-volume checkpoint permissions**: The Docker named volume `flink_checkpoints` initializes owned by `root`, whereas the Flink container runs as user `flink`. If the volume is ever deleted and recreated, run `docker exec -u 0 streamsight-flink-jobmanager chown -R flink:flink /tmp/flink-checkpoints` before submitting a job (or automate initialization in a future hardening pass).
3. **JSON serialization (no Schema Registry enforcement yet)**: Flink consumes and produces validated UTF-8 JSON; Avro/JSON Schema enforcement via Schema Registry (`localhost:8081`) is deferred.
4. **Local single-broker & local filesystem checkpoints**: Kafka runs with `ReplicationFactor=1` and Flink checkpoints persist to a local Docker volume (`file:///tmp/flink-checkpoints`), suitable for local development only.
5. **Single-slot default parallelism**: `parallelism.default: 1` leaves `3` of `4` TaskManager slots available.
6. **Healthchecks & Windows `PATH`**: No Docker healthchecks are defined for `streamsight-schema-registry` or `streamsight-flink-taskmanager`; `docker.exe` is invoked from `C:\Program Files\Docker\Docker\resources\bin` when not on PowerShell `PATH`.
7. **Live trace correlation**: `LogGenerator` emits random `trace_id`/`span_id` values independent of `TraceGenerator` spans; cross-signal trace-to-log correlation is a future enhancement.

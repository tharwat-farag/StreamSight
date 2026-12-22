# StreamSight – Day 2: Telemetry Event Generator

This document covers the Day 2 implementation of the Python-based telemetry event generator for **StreamSight – Real-Time Cloud Observability Data Platform**.

## 1. Architecture

```text
50 Simulated Microservices (ServiceRegistry)
                |
                v
   +------------+------------+
   |            |            |
   v            v            v
LogGenerator  MetricGen   TraceGenerator
   |            |            |
   +------------+------------+
                |
                v
   EventGeneratorOrchestrator
   (total EVENTS_PER_SECOND pacing + graceful shutdown)
                |
                v
     TelemetryKafkaProducer
     (UTF-8 JSON, event_id key, delivery callbacks, flush)
                |
   +------------+------------+
   |            |            |
   v            v            v
telemetry.logs  telemetry.metrics  telemetry.traces
(3 partitions)  (3 partitions)     (3 partitions)
```

- Existing Day 1 Kafka (`localhost:29092`, KRaft mode) and Schema Registry (`http://localhost:8081/subjects`) infrastructure remain unchanged.
- Events are currently serialized as validated UTF-8 JSON (Schema Registry integration is intentionally deferred beyond Day 2).

## 2. Python Package Structure

```text
StreamSight/
├── docs/
│   └── day-2-event-generator.md
├── services/
│   ├── __init__.py
│   └── event_generator/
│       ├── __init__.py
│       ├── config.py
│       ├── kafka_producer.py
│       ├── log_generator.py
│       ├── main.py
│       ├── metric_generator.py
│       ├── orchestrator.py
│       ├── service_registry.py
│       └── trace_generator.py
├── streaming/
│   ├── __init__.py
│   └── schemas/
│       ├── __init__.py
│       ├── log_schema.py
│       ├── metric_schema.py
│       └── trace_schema.py
└── tests/
    ├── __init__.py
    ├── integration/
    │   ├── __init__.py
    │   └── test_kafka_pipeline.py
    └── unit/
        ├── __init__.py
        ├── test_config.py
        ├── test_generators.py
        ├── test_producer_and_orchestrator.py
        └── test_schemas.py
```

`services/event-generator/` was renamed to `services/event_generator/` so imports work cleanly from the repository root (`python -m services.event_generator.main`, `unittest discover`) without `sys.path` workarounds.

## 3. Configuration Variables

Loaded and validated by `services/event_generator/config.py` using `python-dotenv` and an immutable `@dataclass(frozen=True)` `Settings` class:

| Variable | Type | Validation |
|---|---|---|
| `KAFKA_BOOTSTRAP_SERVERS` | `str` | Required, non-empty |
| `KAFKA_TOPIC_LOGS` | `str` | Required, non-empty |
| `KAFKA_TOPIC_METRICS` | `str` | Required, non-empty |
| `KAFKA_TOPIC_TRACES` | `str` | Required, non-empty |
| `SERVICE_COUNT` | `int` | Required, valid integer `> 0` |
| `EVENTS_PER_SECOND` | `int` | Required, valid integer `> 0` (total rate across all services) |

- `.env` is loaded automatically from the project root regardless of the current working directory.
- Invalid or missing values raise `ConfigurationError` (a subclass of `ValueError`) with the exact variable name; invalid values are never silently replaced with defaults.
- `.env` is ignored by Git; `.env.example` documents the variable template.

## 4. Telemetry Event Schemas

All three schemas live under `streaming/schemas/` as frozen dataclasses with `__post_init__` validation, UTC-aware timestamps, UUIDv4 `event_id` values, `to_dict()`, `to_json()`, and `from_dict()`:

- **`LogEvent`** (`log_schema.py`)
  - Fields: `event_id`, `timestamp`, `service_name`, `level`, `message`, `environment`, `trace_id`, `span_id`, `metadata`
  - Allowed levels: `DEBUG`, `INFO`, `WARNING`, `ERROR`, `CRITICAL`
  - Validates 32-hex `trace_id`, 16-hex `span_id`, and strict JSON-serializable `metadata`
- **`MetricEvent`** (`metric_schema.py`)
  - Fields: `event_id`, `timestamp`, `service_name`, `metric_name`, `metric_type`, `metric_value`, `unit`, `environment`, `labels`
  - Allowed types: `Counter`, `Gauge`, `Histogram`
  - Rejects `bool`, `NaN`, `Inf`, and negative values for `Counter` and `Histogram`
- **`TraceEvent`** (`trace_schema.py`)
  - Fields: `event_id`, `timestamp`, `service_name`, `trace_id`, `span_id`, `parent_span_id`, `operation_name`, `duration_ms`, `status`, `attributes`
  - Allowed statuses: `OK`, `ERROR`
  - Rejects self-referencing `parent_span_id == span_id` and negative/non-finite `duration_ms`

### Verified Sample Events (from live Kafka)

**Log (`telemetry.logs`):**
```json
{
  "event_id": "9d09dd3b-feb4-4096-937a-606e47227c12",
  "timestamp": "2026-12-22T21:50:06.549345+00:00",
  "service_name": "profile-service",
  "level": "ERROR",
  "message": "Upstream timeout waiting for response on PUT /api/v1/inventory/stock",
  "environment": "staging",
  "trace_id": "d8ae93fbd978673ad563d56dc887417c",
  "span_id": "2eb52387ab9f4430",
  "metadata": {
    "service_id": "svc-035",
    "region": "eu-west-1",
    "version": "2.1.5",
    "scenario": "timeout",
    "http_method": "PUT",
    "endpoint": "/api/v1/inventory/stock",
    "status_code": 504,
    "timeout_ms": 5000
  }
}
```

**Metric (`telemetry.metrics`):**
```json
{
  "event_id": "df6d3fcd-34e8-4b61-afe5-8b00468a604c",
  "timestamp": "2026-12-22T21:50:07.735006+00:00",
  "service_name": "tracking-service",
  "metric_name": "queue_size",
  "metric_type": "Gauge",
  "metric_value": 53,
  "unit": "messages",
  "environment": "production",
  "labels": {
    "service_id": "svc-048",
    "region": "ap-southeast-1",
    "version": "2.3.0"
  }
}
```

**Trace (`telemetry.traces`):**
```json
{
  "event_id": "8fbe6f5d-053a-4521-9c3e-283f3fd1e2b8",
  "timestamp": "2026-12-22T21:50:07.150821+00:00",
  "service_name": "order-service",
  "trace_id": "63f1bbbc697b65cb81f8c04a4e564cbf",
  "span_id": "6041f10e325abdec",
  "parent_span_id": "2606799cced8c284",
  "operation_name": "finalize_order",
  "duration_ms": 135.68,
  "status": "OK",
  "attributes": {
    "service_id": "svc-005",
    "environment": "staging",
    "region": "us-east-1",
    "version": "2.1.5",
    "span_kind": "INTERNAL",
    "http.status_code": 200
  }
}
```

## 5. Simulated Microservices (`ServiceRegistry`)

- Generates `SERVICE_COUNT` unique simulated services (50 predefined realistic names such as `api-gateway`, `auth-service`, `order-service`, `payment-service`, `inventory-service`, plus deterministic `microservice-XXX` fallback beyond 50).
- Guarantees unique `service_id` (`svc-001`..`svc-NNN`) and unique `service_name`.
- Deterministic metadata (`environment`, `region`, `version`) derived from service index.

## 6. Event Generators

- **`LogGenerator`**: Weighted levels (`DEBUG` 10%, `INFO` 68%, `WARNING` 14%, `ERROR` 6%, `CRITICAL` 2%) covering API requests, database queries, cache hits/misses, health checks, authentication failures, payment failures, and timeouts.
- **`MetricGenerator`**: Generates `cpu_usage_percent`, `memory_usage_percent`, `request_count` (monotonically increasing `Counter`), `request_latency_ms` (`Histogram`), `error_rate_percent`, `active_connections`, `database_query_duration_ms` (`Histogram`), and `queue_size` with per-service baselines and occasional spikes (~8%).
- **`TraceGenerator`**: Generates multi-span traces across realistic call graphs (e.g. `api-gateway` -> `auth-service` + `order-service` -> `payment-service` + `inventory-service`) with shared `trace_id`, unique `span_id`, valid `parent_span_id`, parent duration >= child duration, and downstream error propagation. Falls back cleanly when `SERVICE_COUNT` is small.

## 7. Kafka Producer & Orchestrator

- **`TelemetryKafkaProducer`** (`kafka_producer.py`)
  - Uses `confluent_kafka.Producer` with `client.id="streamsight-event-generator"` and `acks="all"`.
  - Routes logs, metrics, and traces to their configured topics using UTF-8 JSON payloads and `event_id` as the message key.
  - Registers delivery callbacks to track delivered/failed counts globally and per topic.
  - Calls non-blocking `poll(0)` after `produce()`, retries once after `poll(0.5)` on `BufferError`, and flushes outstanding messages during shutdown.
- **`EventGeneratorOrchestrator`** (`orchestrator.py`)
  - Paces emission to match `EVENTS_PER_SECOND` across all event types combined using `time.monotonic()`.
  - Uses a shuffled round-robin service cycle for balanced coverage across all 50 services.
  - Buffers multi-span traces in a FIFO queue so spans share their `trace_id` while staying within the target rate.
  - Supports graceful shutdown via `SIGINT`/`SIGTERM` (Ctrl+C), flushes pending Kafka messages, and logs summary stats.

## 8. Running the Generator (Windows PowerShell)

All commands run from `C:\Users\Admin\Downloads\StreamSight`.

```powershell
# Validate configuration without connecting to Kafka
.\.venv\Scripts\python.exe -m services.event_generator.main --check-config

# Run continuously (stop with Ctrl+C)
.\.venv\Scripts\python.exe -m services.event_generator.main

# Run a bounded batch (e.g. 60 total events with reproducible seed)
.\.venv\Scripts\python.exe -m services.event_generator.main --max-events 60 --seed 2026

# Run for a fixed duration (seconds)
.\.venv\Scripts\python.exe -m services.event_generator.main --duration-seconds 30
```

## 9. Verifying Kafka Topics & Messages (Windows PowerShell)

```powershell
# Verify topic metadata (expects 3 partitions, rf=1 on each topic)
.\.venv\Scripts\python.exe -c "from confluent_kafka.admin import AdminClient; md = AdminClient({'bootstrap.servers': 'localhost:29092'}).list_topics(timeout=5); [print(f'{t}: partitions={len(md.topics[t].partitions)}, rf={len(md.topics[t].partitions[0].replicas)}') for t in ('telemetry.logs', 'telemetry.metrics', 'telemetry.traces')]"

# Verify Schema Registry endpoint responds
Invoke-RestMethod -Uri "http://localhost:8081/subjects"
```

## 10. Running Automated Tests (Windows PowerShell)

Uses Python's built-in `unittest` (no extra packages added to `requirements.txt`).

```powershell
# Unit tests (no Kafka required)
.\.venv\Scripts\python.exe -m unittest discover -s tests/unit -v

# Integration tests (requires Kafka reachable at localhost:29092)
.\.venv\Scripts\python.exe -m unittest discover -s tests/integration -v
```

### Verified Test Results

- Unit tests: **25 passed** in `0.594s`
- Integration tests: **1 passed** in `1.293s` against live Kafka (`localhost:29092`)
- Bounded live run (`--max-events 60 --seed 2026`):
  - Generated: `60` (`logs=21`, `metrics=11`, `traces=28`)
  - Delivered: `60`, Failed: `0`
  - Elapsed: `5.96s` (`10.07 events/s` vs `10 events/s` target)
  - Consumer check across all 3 topics confirmed `66` valid Day 2 events (including prior integration test events), `0` duplicate IDs, all UTC timestamps valid, and all `37` observed service names present in `ServiceRegistry(50)` (`5` pre-existing Day 1 manual messages in `telemetry.logs` were safely skipped).

## 11. Known Limitations

- **JSON without Schema Registry enforcement**: Events are published as validated UTF-8 JSON; Avro/JSON Schema registration against Schema Registry (`localhost:8081`) is deferred to a later stage.
- **Bounded stop mid-trace**: Stopping with `--max-events` or `Ctrl+C` stops immediately after the limit/signal, so the last trace in flight may only emit a subset of its spans (observed as one 2-span trace during the 60-event run).
- **Docker CLI check**: In the automated terminal session, `docker` was not on the Windows PowerShell `PATH`, so Kafka and Schema Registry health were verified via TCP (`localhost:29092`), Kafka `AdminClient` metadata, live produce/consume, and Schema Registry HTTP (`http://localhost:8081/subjects`).
- **Pre-existing Day 1 messages**: `telemetry.logs` contains 5 earlier non-schema test records from Day 1; consumers and integration tests handle/skip them safely without altering topic data.
- **In-memory metric baselines**: `MetricGenerator` tracks per-service counter totals in memory; restarting the generator resets cumulative `request_count` baselines.

# StreamSight Apache Flink Job (`streaming/jobs/flink`)

Real-time PyFlink DataStream job that consumes raw Kafka telemetry topics, validates records (routing malformed events to DLQ topics), normalizes and enriches valid events using `ServiceRegistry`, and emits 1-minute tumbling event-time window aggregations.

## Modules

- `config.py` — Immutable `FlinkJobConfig` with validation and env loading.
- `kafka_sources.py` — `KafkaSource` builder (`kafka:9092`, dedicated consumer group, explicit offset init).
- `kafka_sinks.py` — `KafkaSink` builder (`AT_LEAST_ONCE` delivery guarantee).
- `validators.py` — Strict JSON & schema validation reusing `streaming.schemas`, plus DLQ record builder.
- `transformations.py` — Field normalization preserving `event_id` and original event `timestamp`, adding `processed_at`, `processing_stage`, and `source_topic`.
- `enrichments.py` — Deterministic service metadata enrichment reusing `services.event_generator.service_registry.ServiceRegistry`.
- `aggregations.py` — Log, metric (type-safe: no average on `Counter`), and trace (distinct trace vs span metrics) window aggregations.
- `telemetry_job.py` — Main PyFlink DataStream entrypoint.

## Submit Job (from Windows PowerShell)

```powershell
$env:PATH = "C:\Program Files\Docker\Docker\resources\bin;" + $env:PATH
docker exec -d streamsight-flink-jobmanager `
  flink run -d -py /opt/flink/usrlib/streaming/jobs/flink/telemetry_job.py
```

Flink Web UI: `http://localhost:8082`

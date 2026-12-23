# StreamSight --- Real-Time Cloud Observability Data Platform

An end-to-end, production-style Data Engineering platform designed to
demonstrate how distributed-system telemetry can be ingested, processed,
validated, stored, orchestrated, and exposed through an observability
dashboard.

StreamSight simulates **50 microservices** generating structured Logs,
Metrics, and Distributed Traces. The platform combines Apache Kafka,
Apache Flink, ClickHouse, MinIO, Apache Iceberg, Apache Airflow,
FastAPI, and Next.js to demonstrate a complete streaming data
engineering architecture.

**Public Demo:** [Open StreamSight
Dashboard](https://stream-sight.vercel.app)

> **Public demo scope:** The dashboard is publicly accessible and uses a
> static telemetry snapshot served by the deployed API. Visitors can
> explore the interface, sample telemetry, filters, charts, and tables
> without installing the local infrastructure. The Kafka/Flink streaming
> pipeline and its supporting infrastructure are implemented for local
> execution; they are not presented as a continuously running public
> cloud cluster.

------------------------------------------------------------------------

## 1. Project Overview

StreamSight demonstrates an end-to-end observability data platform built
around three major telemetry signals:

-   **Logs:** Structured application and service events.
-   **Metrics:** Numeric measurements and operational indicators.
-   **Distributed Traces:** Request flows and relationships between
    service spans.

The platform focuses on reliable ingestion, event-time processing,
analytical storage, data quality, orchestration, and read-only data
serving.

### Key Engineering Capabilities

-   Simulated telemetry generation across 50 microservices.
-   Distributed event ingestion through Apache Kafka.
-   Schema validation and malformed-event handling.
-   Real-time stream processing with Apache Flink.
-   Event-time windowed aggregations.
-   Dual-storage ingestion into ClickHouse and MinIO/Iceberg.
-   Explicit `AT_LEAST_ONCE` delivery semantics.
-   Retry handling, idempotency, and reconciliation.
-   Dead Letter Queue (DLQ) monitoring.
-   Scheduled data quality and operational workflows through Airflow.
-   Parameterized, read-only FastAPI endpoints.
-   Interactive Next.js observability dashboard.
-   Public dashboard and API deployment using Vercel Demo Mode.

------------------------------------------------------------------------

## 2. Problem & Engineering Objective

Modern distributed systems generate continuous and heterogeneous
telemetry across multiple services. Without a reliable data platform,
engineering teams may struggle to:

-   Collect telemetry from distributed services.
-   Process high-volume events consistently.
-   Detect malformed or invalid records.
-   Analyze historical and operational data.
-   Identify ingestion failures and duplicate deliveries.
-   Reconcile analytical and lakehouse storage.
-   Monitor data quality and pipeline reliability.
-   Expose operational insights through a unified interface.

StreamSight addresses these challenges through a modular architecture
that separates event generation, transport, processing, storage,
orchestration, and data serving.

------------------------------------------------------------------------

## 3. Architecture

``` mermaid
flowchart LR
    GEN["Python Event Generator<br/>(50 Microservices)"]
    K["Apache Kafka 7.9.0<br/>(KRaft) + Schema Registry"]
    F["Apache Flink 1.20.1<br/>(PyFlink)"]
    ING["Storage Ingestor<br/>(Idempotent Dual-Writer)"]
    DLQ["Dead Letter Queue Topics"]
    CH["ClickHouse 24.8<br/>(MergeTree)"]
    ICE["MinIO + Apache Iceberg v2<br/>(Parquet Lakehouse)"]
    AF["Apache Airflow 2.10.5<br/>(LocalExecutor + PostgreSQL)"]
    API["FastAPI<br/>Read-Only Data Serving"]
    UI["Next.js<br/>Observability Dashboard"]

    GEN --> K
    K --> F
    F --> ING
    F --> DLQ
    ING --> CH
    ING --> ICE
    AF -.-> CH
    AF -.-> ICE
    AF -.-> DLQ
    CH --> API
    API --> UI
```

### Architecture Layers

  -----------------------------------------------------------------------
  Layer                               Responsibility
  ----------------------------------- -----------------------------------
  Event Generation                    Simulates telemetry from
                                      distributed microservices

  Event Transport                     Kafka topics and schema management

  Stream Processing                   Validation, enrichment, routing,
                                      and aggregation

  Analytical Storage                  ClickHouse analytical tables

  Lakehouse Storage                   MinIO, Iceberg, and Parquet

  Reliability                         Retries, idempotency,
                                      reconciliation, and DLQs

  Orchestration                       Airflow DAGs and operational
                                      workflows

  Data Serving                        Read-only FastAPI endpoints

  Visualization                       Next.js observability dashboard
  -----------------------------------------------------------------------

------------------------------------------------------------------------

## 4. Technology Stack

  Layer                   Technology
  ----------------------- -------------------------------------------------
  Programming Language    Python 3.13
  Event Generation        Python, `confluent-kafka` 2.16.2
  Event Transport         Apache Kafka 7.9.0 (KRaft)
  Schema Management       Confluent Schema Registry 7.9.0
  Stream Processing       Apache Flink 1.20.1
  Stream Processing API   PyFlink 1.20.1
  Real-Time Analytics     ClickHouse 24.8.12.28
  Table Engine            MergeTree
  Historical Lakehouse    MinIO, Apache Iceberg v2
  File Format             Apache Parquet
  Lakehouse Library       PyIceberg 0.11.1
  Reliability             SQLite idempotency store, retries, backoff, DLQ
  Orchestration           Apache Airflow 2.10.5
  Workflow Executor       LocalExecutor
  Metadata Database       PostgreSQL 16
  Backend                 FastAPI 0.115.6
  Data Validation         Pydantic v2
  API Server              Uvicorn 0.34.0
  Database Client         `clickhouse-connect` 1.14.0
  Frontend                Next.js 15.5.31
  UI Framework            React 19
  Language                TypeScript 5.7
  Styling                 Tailwind CSS 3.4
  Visualization           Recharts 2.15
  Icons                   Lucide Icons
  Containerization        Docker and Docker Compose
  Frontend Deployment     Vercel
  API Deployment          Vercel (Static Demo Data Mode)

------------------------------------------------------------------------

## 5. Kafka Topics & Event Flow

StreamSight uses separate Kafka topics to isolate raw telemetry,
processed events, dead-letter records, and analytical aggregations.

  -----------------------------------------------------------------------
  Category                            Topics
  ----------------------------------- -----------------------------------
  Raw Telemetry                       `telemetry.logs`,
                                      `telemetry.metrics`,
                                      `telemetry.traces`

  Processed Streams                   `processed.logs`,
                                      `processed.metrics`,
                                      `processed.traces`

  Dead Letter Queues                  `telemetry.logs.dlq`,
                                      `telemetry.metrics.dlq`,
                                      `telemetry.traces.dlq`

  Windowed Aggregates                 `analytics.log_aggregates`,
                                      `analytics.metric_aggregates`,
                                      `analytics.trace_aggregates`
  -----------------------------------------------------------------------

### Event Processing Flow

1.  Microservices generate structured telemetry.
2.  The event generator publishes records to Kafka.
3.  Flink consumes and validates incoming events.
4.  Valid events are enriched and processed.
5.  Invalid records are routed to DLQ topics.
6.  Windowed aggregations are calculated.
7.  Processed events are delivered to the storage ingestion layer.
8.  The storage layer writes to ClickHouse and Iceberg.
9.  Airflow performs scheduled quality and reconciliation workflows.
10. FastAPI exposes read-only analytical results to the dashboard.

------------------------------------------------------------------------

## 6. Reliability & Delivery Semantics

Reliability is a core engineering concern in StreamSight.

### Delivery Guarantee

**`AT_LEAST_ONCE`**

The platform explicitly uses at-least-once delivery semantics and does
not claim exactly-once processing.

### Idempotency & Storage

-   A persistent SQLite idempotency store tracks processed event
    identities.
-   Kafka offsets are committed only after both ClickHouse and Iceberg
    writes succeed.
-   ClickHouse uses the standard `MergeTree` engine.
-   Duplicate deliveries remain observable instead of being silently
    hidden by `ReplacingMergeTree`.
-   Historical duplicate records are handled transparently in data
    quality reporting.

### Failure Handling

-   Retry mechanisms with backoff and jitter.
-   Dead Letter Queue routing for invalid records.
-   Read-only DLQ inspection.
-   Storage reconciliation.
-   Dry-run recovery and backfill planning.
-   Explicit distinction between observed service activity and actual
    health checks.

### API Database Concurrency

`services/api/db.py` maintains thread-local `clickhouse_connect` clients
through `threading.local()` so parallel dashboard requests do not share
the same client session.

------------------------------------------------------------------------

## 7. Airflow Orchestration

Apache Airflow coordinates scheduled data quality checks and operational
workflows.

  --------------------------------------------------------------------------------------
  DAG                                    Schedule                Responsibility
  -------------------------------------- ----------------------- -----------------------
  `streamsight_daily_data_quality`       `@daily`                Validates tables and
                                                                 data quality rules

  `streamsight_storage_reconciliation`   Every 6 hours           Compares ClickHouse and
                                                                 Iceberg

  `streamsight_dlq_monitoring`           Every hour              Performs read-only DLQ
                                                                 inspection

  `streamsight_recovery_workflow`        Manual                  Dry-run recovery
                                                                 planning

  `streamsight_backfill_workflow`        Manual                  Date-range validation
                                                                 and backfill planning
  --------------------------------------------------------------------------------------

### Workflow Safety

-   Reconciliation uses read-only Iceberg metadata access.
-   Recovery workflows default to `dry_run=True`.
-   Backfill workflows perform planning and date-range validation.
-   Unsafe automated raw DLQ replay is blocked.

------------------------------------------------------------------------

## 8. FastAPI Data Serving Layer

The FastAPI backend exposes read-only endpoints for dashboard analytics
and operational exploration.

  ------------------------------------------------------------------------
  Method & Path                        Purpose
  ------------------------------------ -----------------------------------
  `GET /health`                        API status and environment
                                       information

  `GET /api/v1/analytics/overview`     Summary KPIs and telemetry totals

  `GET /api/v1/analytics/services`     Service activity, errors, and
                                       latency

  `GET /api/v1/analytics/errors`       Error breakdown and trends

  `GET /api/v1/analytics/latency`      Average, P50, P95, and maximum
                                       durations

  `GET /api/v1/analytics/timeseries`   Bucketed logs, metrics, traces, and
                                       errors

  `GET /api/v1/logs`                   Log search, filtering, sorting, and
                                       pagination

  `GET /api/v1/metrics`                Metric selection and aggregation

  `GET /api/v1/traces`                 Trace lookup and span exploration

  `GET /api/v1/pipeline/health`        Platform component probe status

  `GET /api/v1/quality/summary`        Read-only data quality summary
  ------------------------------------------------------------------------

The API uses parameterized, read-only data access and environment-based
configuration. Security and configuration practices are summarized in
Section 16.

------------------------------------------------------------------------

## 9. Observability Dashboard

The Next.js dashboard provides a unified interface for exploring
telemetry and operational data.

### Dashboard Sections

  -----------------------------------------------------------------------
  Section                             Capabilities
  ----------------------------------- -----------------------------------
  Overview                            KPI cards, event trends, event
                                      distribution, error trends, service
                                      activity, recent logs

  Metrics Explorer                    Metric selection, aggregation
                                      intervals, independent unit groups,
                                      charts, and data tables

  Logs Explorer                       Full-text search, severity filters,
                                      sorting, pagination, structured
                                      metadata

  Distributed Tracing                 Trace ID lookup, status and
                                      duration filters, span waterfall

  Services Monitoring                 Service activity, observed
                                      telemetry, error and latency
                                      information

  Pipeline Health                     Platform component health and
                                      connectivity visibility

  Data Quality                        Raw and aggregate table summaries,
                                      duplicate rates, and quality
                                      indicators
  -----------------------------------------------------------------------

### Visualization Accuracy

-   Overview time-series charts use proportional UTC time axes.
-   Missing time intervals remain visible as gaps; missing buckets are
    not zero-filled or interpolated.
-   Metrics are separated by measurement unit.
-   Independent metric series are not incorrectly connected.
-   Original metric values are preserved.
-   Sparse observations remain distinguishable from continuous activity.

The dashboard also distinguishes static demo data, observed telemetry
activity, actual infrastructure health checks, and unknown or unprobed
component status.

------------------------------------------------------------------------

## 10. Public Demo & Deployment

StreamSight provides a publicly accessible dashboard and API so visitors
can explore the application without installing the local infrastructure.

### Public Services

  ---------------------------------------------------------------------------------------------------
  Service                             Public URL
  ----------------------------------- ---------------------------------------------------------------
  Observability Dashboard             [Open StreamSight](https://stream-sight.vercel.app)

  FastAPI Backend                     [Open API](https://streamsight-api-sooty.vercel.app)

  Swagger / OpenAPI Docs              [Explore API
                                      Documentation](https://streamsight-api-sooty.vercel.app/docs)

  API Health Check                    [Check API
                                      Health](https://streamsight-api-sooty.vercel.app/health)

  Source Code                         [GitHub
                                      Repository](https://github.com/tharwat-farag/StreamSight)
  ---------------------------------------------------------------------------------------------------

### Public Demo Mode

The public deployment uses:

`DATA_SOURCE_MODE=demo`

This mode serves pre-generated, compressed telemetry snapshots through
the FastAPI backend. The snapshot includes:

-   Logs
-   Metrics
-   Distributed traces
-   Log aggregates
-   Metric aggregates
-   Trace aggregates

Visitors can explore the dashboard interface, filters, charts, tables,
and analytics without requiring access to the original local
infrastructure.

### Deployment Architecture

  Component          Deployment
  ------------------ ------------------------------------
  Frontend           Vercel
  Backend API        Vercel
  Public Demo Data   Compressed static NDJSON snapshots
  Kafka              Local Docker infrastructure
  Flink              Local Docker infrastructure
  ClickHouse         Local Docker infrastructure
  MinIO / Iceberg    Local Docker infrastructure
  Airflow            Local Docker infrastructure

**Deployment distinction:** The public dashboard and API are deployed
and accessible. The public demo is based on a static snapshot; it is not
a publicly hosted live Kafka/Flink streaming environment. No public URLs
are advertised for infrastructure services that are not deployed as
public services.

------------------------------------------------------------------------

## 11. Twenty-Stage Engineering Roadmap

StreamSight was developed through a series of engineering stages
covering architecture, infrastructure, streaming, storage, reliability,
orchestration, API development, visualization, deployment, and final
stabilization.

The roadmap presents the broader engineering lifecycle rather than
limiting the project to its initial implementation phases.

### Phase 1 --- Foundations & Infrastructure

  -----------------------------------------------------------------------
  Stage                               Engineering Focus
  ----------------------------------- -----------------------------------
  Day 1                               Project foundations, requirements
                                      analysis, scope definition,
                                      architecture planning, and
                                      repository structure

  Day 2                               Development environment, Docker
                                      configuration, infrastructure
                                      services, and local environment
                                      preparation

  Day 3                               Apache Kafka, KRaft configuration,
                                      Schema Registry, topic design, and
                                      event transport
  -----------------------------------------------------------------------

### Phase 2 --- Event Generation & Stream Processing

  -----------------------------------------------------------------------
  Stage                               Engineering Focus
  ----------------------------------- -----------------------------------
  Day 4                               Python event generator,
                                      microservice simulation, and
                                      telemetry generation

  Day 5                               Event contracts, schema validation,
                                      serialization, and Kafka publishing

  Day 6                               Apache Flink integration, stream
                                      consumption, validation, and
                                      enrichment

  Day 7                               Event-time processing, windowed
                                      aggregations, and stream routing
  -----------------------------------------------------------------------

### Phase 3 --- Storage & Lakehouse Engineering

  -----------------------------------------------------------------------
  Stage                               Engineering Focus
  ----------------------------------- -----------------------------------
  Day 8                               ClickHouse analytical schema design
                                      and table implementation

  Day 9                               MinIO object storage, Apache
                                      Iceberg tables, and Parquet data
                                      organization

  Day 10                              Dual-storage ingestion and
                                      ClickHouse/Iceberg write
                                      coordination
  -----------------------------------------------------------------------

### Phase 4 --- Reliability & Data Quality

  -----------------------------------------------------------------------
  Stage                               Engineering Focus
  ----------------------------------- -----------------------------------
  Day 11                              Idempotency, delivery semantics,
                                      retries, and failure handling

  Day 12                              Dead Letter Queues, invalid record
                                      inspection, and data quality
                                      validation

  Day 13                              Storage reconciliation, duplicate
                                      analysis, and consistency checks
  -----------------------------------------------------------------------

### Phase 5 --- Orchestration & Data Serving

  -----------------------------------------------------------------------
  Stage                               Engineering Focus
  ----------------------------------- -----------------------------------
  Day 14                              Apache Airflow configuration, DAG
                                      development, and scheduling

  Day 15                              Recovery planning, backfill
                                      workflows, and operational safety

  Day 16                              FastAPI architecture, read-only
                                      endpoints, query validation, and
                                      API integration
  -----------------------------------------------------------------------

### Phase 6 --- Dashboard & Observability

  -----------------------------------------------------------------------
  Stage                               Engineering Focus
  ----------------------------------- -----------------------------------
  Day 17                              Next.js dashboard architecture,
                                      layout, navigation, and design
                                      system

  Day 18                              Analytics views, Metrics Explorer,
                                      Logs Explorer, and Distributed
                                      Tracing

  Day 19                              Pipeline Health, Data Quality,
                                      time-series visualization, and
                                      frontend/backend integration
  -----------------------------------------------------------------------

### Phase 7 --- Production Preparation & Finalization

  -----------------------------------------------------------------------
  Stage                               Engineering Focus
  ----------------------------------- -----------------------------------
  Day 20                              Regression testing, deployment
                                      preparation, public demo
                                      configuration, final audit,
                                      documentation, and release
                                      readiness

  -----------------------------------------------------------------------

> **Roadmap note:** These stages organize the engineering scope into a
> broader development lifecycle. They do not imply that twenty separate
> day-specific documentation files exist. The available implementation
> documents are listed in Section 18.

------------------------------------------------------------------------

## 12. Data Quality & Validation

Data quality is integrated throughout the ingestion, processing,
storage, and serving layers.

### Validation Areas

-   Schema validation.
-   Required field validation.
-   Malformed event detection.
-   Duplicate delivery analysis.
-   Raw versus aggregate table separation.
-   ClickHouse and Iceberg reconciliation.
-   DLQ inspection.
-   Read-only quality summaries.

### Duplicate Handling

StreamSight intentionally preserves visibility into duplicate deliveries
associated with `AT_LEAST_ONCE` processing. Duplicate records are not
silently removed from the underlying analytical storage.

The dashboard distinguishes raw event tables from aggregate tables and
presents duplicate information as a data quality indicator.

------------------------------------------------------------------------

## 13. Testing & Verification

The project includes unit, integration, regression, and
application-level validation.

### Python Unit Tests

Run from the repository root in the configured Python environment:

``` powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests/unit -v
```

### Kafka & Flink Integration Tests

These tests require the relevant local infrastructure to be running:

``` powershell
.\.venv\Scripts\python.exe -m unittest tests.integration.test_kafka_pipeline tests.integration.test_flink_pipeline -v
```

### API Tests

The API test suite should be run using the API test module and
environment configured in the repository. If using the existing Linux
API container test setup:

``` powershell
docker exec streamsight-api python -m unittest discover -s /tmp -p test_api_day7.py -v
```

The container command depends on the test file being present at
`/tmp/test_api_day7.py`; it is not a standalone command for a fresh
clone.

### Frontend Regression Tests

Run from the `frontend` directory after installing dependencies:

``` powershell
npm ci
node --test tests/regression.test.mjs
```

### TypeScript, Linting & Production Build

Run these commands from the `frontend` directory:

``` powershell
npm run typecheck
npm run lint
npm run build
```

### Validation Principles

-   Preserve existing infrastructure data during testing.
-   Do not reset Kafka topics or offsets as part of ordinary
    verification.
-   Do not delete Docker volumes or persistent storage.
-   Keep secrets and local environment files out of Git.
-   Validate public demo behavior separately from local streaming
    behavior.

------------------------------------------------------------------------

## 14. Repository Structure

The repository is organized by engineering responsibility.

``` text
StreamSight/
├── api/
│   └── index.py
├── analytics/
├── docs/
│   ├── event-generation.md
│   ├── flink-stream-processing.md
│   ├── storage-and-lakehouse.md
│   ├── reliability-and-data-quality.md
│   ├── airflow-orchestration.md
│   ├── data-serving-and-dashboard.md
│   ├── dashboard-ui-final-review.md
│   ├── public-demo-deployment.md
│   ├── final-verification-and-stabilization.md
│   ├── vercel-render-clickhouse-deployment.md
│   ├── project-completion-and-deployment-readiness.md
│   └── screenshots/
├── frontend/
│   ├── src/
│   │   ├── app/
│   │   ├── components/
│   │   ├── lib/
│   │   └── types/
│   ├── tests/
│   └── package.json
├── orchestration/
├── reliability/
├── services/
│   └── api/
│       └── demo_data/
├── storage/
├── streaming/
├── tests/
│   ├── unit/
│   └── integration/
├── docker-compose.yml
├── pyproject.toml
├── requirements.txt
├── render.yaml
└── README.md
```

> This is a high-level structural overview. Individual directories may
> contain additional implementation modules and configuration files.

------------------------------------------------------------------------

## 15. Local Development

The complete streaming infrastructure can be run by developers who want
to reproduce the engineering environment. Local services are development
endpoints and are not public links.

### Prerequisites

-   Docker Desktop
-   Docker Compose
-   Python 3.13
-   Node.js and npm
-   Git

### Setup

1.  Clone the repository:

``` powershell
git clone https://github.com/tharwat-farag/StreamSight.git
cd StreamSight
```

2.  Create the local environment file:

``` powershell
Copy-Item .env.example .env
```

3.  Configure local credentials and environment variables in `.env`.

4.  Start the infrastructure:

``` powershell
docker compose up -d
```

5.  Follow the component documentation to initialize and run the event
    generator, stream processing jobs, storage ingestion, API, and
    frontend.

> These instructions are for developers reproducing the local
> infrastructure. Visitors who only want to explore the public dashboard
> do not need to perform this setup.

------------------------------------------------------------------------

## 16. Security & Configuration

Security and configuration practices include:

-   Environment-based configuration.
-   No committed `.env` files.
-   No database credentials in `NEXT_PUBLIC_*` variables.
-   Read-only analytical API access.
-   Parameterized SQL queries.
-   Strict CORS configuration.
-   API rate limiting.
-   No secrets exposed in health responses.
-   Separation of public demo data from local infrastructure
    credentials.

Never commit `.env` files, database passwords, API tokens, or private
credentials.

------------------------------------------------------------------------

## 17. Known Limitations & Engineering Decisions

### Public Deployment

-   The public dashboard currently uses a static demo snapshot.
-   The public API does not connect to the local Kafka/Flink
    infrastructure.
-   Public demo data does not update from a live streaming pipeline.
-   Infrastructure services are not advertised as publicly accessible
    endpoints.

### Streaming Infrastructure

-   Delivery semantics are `AT_LEAST_ONCE`, not exactly-once.
-   Historical duplicate records may exist due to earlier replay
    behavior.
-   The Storage Ingestor does not expose an HTTP health endpoint.
-   Its status may therefore be reported as `unknown` when it cannot be
    directly probed.

### Storage

-   Local development uses a single-writer SQLite Iceberg catalog.
-   Airflow accesses the catalog through snapshot copies and
    `StaticTable` metadata access.

### Windows Testing

-   Windows Application Control may block the PyArrow native DLL in
    certain host environments.
-   Relevant tests can be verified inside Linux Docker containers.

These limitations are documented to distinguish implemented capabilities
from services that are not part of the public deployment.

------------------------------------------------------------------------

## 18. Technical Documentation

The following documents provide detailed implementation records for the
engineering components and project lifecycle.

### Component Implementation Records

  ---------------------------------------------------------------------------------------------------------
  Document                                                              Description
  --------------------------------------------------------------------- -----------------------------------
  [Event Generation](docs/event-generation.md)                          Python telemetry generation and
                                                                        Kafka publishing

  [Flink Stream Processing](docs/flink-stream-processing.md)            Stream processing, event
                                                                        validation, enrichment, and
                                                                        event-time operations

  [Storage & Lakehouse](docs/storage-and-lakehouse.md)                  ClickHouse, MinIO, Apache Iceberg,
                                                                        and Parquet implementation

  [Reliability & Data                                                   Idempotency, retry mechanisms,
  Quality](docs/reliability-and-data-quality.md)                        DLQs, and data quality controls

  [Airflow                                                              Airflow DAGs, scheduling,
  Orchestration](docs/airflow-orchestration.md)                         reconciliation, and operational
                                                                        workflows

  [Data Serving & Dashboard](docs/data-serving-and-dashboard.md)        FastAPI data serving and Next.js
                                                                        dashboard implementation
  ---------------------------------------------------------------------------------------------------------

### Project-Level Documentation

  -----------------------------------------------------------------------------------------------------
  Document                                                          Description
  ----------------------------------------------------------------- -----------------------------------
  [Dashboard UI Final                                               Dashboard UI/UX implementation
  Review](docs/dashboard-ui-final-review.md)                        and visual verification record

  [Public Demo                                                      Static demo snapshot deployment
  Deployment](docs/public-demo-deployment.md)                       guide and architecture notes

  [Final Verification &                                             Regression testing, system
  Stabilization](docs/final-verification-and-stabilization.md)      validation, integration checks, and
                                                                    final stabilization

  [Cloud Deployment                                                 Deployment architecture,
  Guide](docs/vercel-render-clickhouse-deployment.md)               environment configuration, and
                                                                    cloud deployment procedures

  [Project Completion & Deployment                                  Project readiness, deployment
  Readiness](docs/project-completion-and-deployment-readiness.md)   status, architecture limitations,
                                                                    and final assessment
  -----------------------------------------------------------------------------------------------------

> The twenty-stage development lifecycle is documented in Section 11.
> This section is an index of the technical documentation files
> currently listed in the repository; it is not a second roadmap.

------------------------------------------------------------------------

## 19. Project Status

  Area                                   Status
  -------------------------------------- --------------
  Event Generation                       Implemented
  Kafka Ingestion                        Implemented
  Schema Registry Integration            Implemented
  Flink Stream Processing                Implemented
  Event-Time Aggregations                Implemented
  ClickHouse Storage                     Implemented
  MinIO / Iceberg Lakehouse              Implemented
  Dual-Storage Ingestion                 Implemented
  Reliability & Idempotency              Implemented
  DLQ Monitoring                         Implemented
  Airflow Orchestration                  Implemented
  FastAPI Data Serving                   Implemented
  Next.js Dashboard                      Implemented
  Frontend Regression Tests              Implemented
  Public Dashboard Deployment            Deployed
  Public Demo API                        Deployed
  Public Live Streaming Infrastructure   Not deployed

------------------------------------------------------------------------

## 20. Future Improvements

Potential future engineering extensions include:

-   Deploying a continuously running cloud Kafka cluster.
-   Deploying Flink as a managed or cloud-hosted processing service.
-   Connecting the public API to a persistent cloud analytical database.
-   Implementing continuously refreshed public telemetry.
-   Adding authentication and role-based access control.
-   Adding infrastructure-level monitoring and alerting.
-   Extending data retention and historical analytics capabilities.
-   Automating cloud deployment and infrastructure provisioning.

------------------------------------------------------------------------

## 21. Author

**Tharwat Farag**

Data Engineering \| Streaming Data Platforms \| Analytics Engineering

-   GitHub: [tharwat-farag](https://github.com/tharwat-farag)
-   LinkedIn: [Tharwat
    Farag](https://www.linkedin.com/in/tharwat-farag/)

------------------------------------------------------------------------

## License

This project is maintained as an engineering portfolio project. Refer to
the repository's license file for applicable usage and distribution
terms.

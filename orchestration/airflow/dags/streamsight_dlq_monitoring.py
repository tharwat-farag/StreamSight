"""DAG 3: Strictly read-only monitoring of Kafka Dead Letter Queue topics."""

from __future__ import annotations

from datetime import datetime, timezone

from airflow import DAG
from airflow.operators.python import PythonOperator

from streamsight_common import (
    DEFAULT_TASK_ARGS,
    run_dlq_monitoring,
    task_failure_callback,
)

with DAG(
    dag_id="streamsight_dlq_monitoring",
    description="Read-only inspection and error categorization for telemetry DLQ topics.",
    start_date=datetime(2026, 12, 1, tzinfo=timezone.utc),
    schedule="0 * * * *",
    catchup=False,
    max_active_runs=1,
    default_args={**DEFAULT_TASK_ARGS, "on_failure_callback": task_failure_callback},
    tags=["streamsight", "dlq", "monitoring", "day6"],
) as dag:
    inspect_dlqs = PythonOperator(
        task_id="inspect_dlq_topics_readonly",
        python_callable=run_dlq_monitoring,
        # Flag non-empty DLQs in structured report without deleting/replaying or failing read-only scan.
        op_kwargs={"fail_on_non_empty": False},
    )

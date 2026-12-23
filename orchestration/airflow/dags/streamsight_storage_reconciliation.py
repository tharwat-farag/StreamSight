"""DAG 2: Scheduled ClickHouse vs Apache Iceberg storage reconciliation."""

from __future__ import annotations

from datetime import datetime, timezone

from airflow import DAG
from airflow.operators.python import PythonOperator

from streamsight_common import (
    DEFAULT_TASK_ARGS,
    check_clickhouse_connectivity,
    check_iceberg_connectivity,
    run_storage_reconciliation,
    task_failure_callback,
)

with DAG(
    dag_id="streamsight_storage_reconciliation",
    description="Reconcile record identities and counts between ClickHouse and Apache Iceberg.",
    start_date=datetime(2026, 12, 1, tzinfo=timezone.utc),
    schedule="0 */6 * * *",
    catchup=False,
    max_active_runs=1,
    default_args={**DEFAULT_TASK_ARGS, "on_failure_callback": task_failure_callback},
    tags=["streamsight", "reconciliation", "day6"],
) as dag:
    check_ch = PythonOperator(
        task_id="check_clickhouse_connectivity",
        python_callable=check_clickhouse_connectivity,
    )
    check_ice = PythonOperator(
        task_id="check_iceberg_connectivity",
        python_callable=check_iceberg_connectivity,
    )
    reconcile = PythonOperator(
        task_id="reconcile_clickhouse_and_iceberg",
        python_callable=run_storage_reconciliation,
        op_kwargs={"max_missing_allowed": 0},
    )

    [check_ch, check_ice] >> reconcile

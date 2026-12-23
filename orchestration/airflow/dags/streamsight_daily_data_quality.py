"""DAG 1: Scheduled daily data quality validation across ClickHouse and Iceberg."""

from __future__ import annotations

from datetime import datetime, timezone

from airflow import DAG
from airflow.operators.python import PythonOperator

from streamsight_common import (
    DEFAULT_TASK_ARGS,
    check_clickhouse_connectivity,
    check_iceberg_connectivity,
    run_data_quality_checks,
    task_failure_callback,
    verify_expected_tables,
)


def _verify_tables_task(**context):
    ti = context["ti"]
    ch_info = ti.xcom_pull(task_ids="check_clickhouse_connectivity")
    ice_info = ti.xcom_pull(task_ids="check_iceberg_connectivity")
    return verify_expected_tables(ch_info, ice_info)


with DAG(
    dag_id="streamsight_daily_data_quality",
    description="Validate ClickHouse and Iceberg connectivity, table presence, and data quality rules.",
    start_date=datetime(2026, 12, 1, tzinfo=timezone.utc),
    schedule="@daily",
    catchup=False,
    max_active_runs=1,
    default_args={**DEFAULT_TASK_ARGS, "on_failure_callback": task_failure_callback},
    tags=["streamsight", "data-quality", "day6"],
) as dag:
    check_ch = PythonOperator(
        task_id="check_clickhouse_connectivity",
        python_callable=check_clickhouse_connectivity,
    )
    check_ice = PythonOperator(
        task_id="check_iceberg_connectivity",
        python_callable=check_iceberg_connectivity,
    )
    verify_tables = PythonOperator(
        task_id="verify_expected_tables",
        python_callable=_verify_tables_task,
    )
    validate_quality = PythonOperator(
        task_id="run_data_quality_validation",
        python_callable=run_data_quality_checks,
        op_kwargs={"sample_limit": 100},
    )

    [check_ch, check_ice] >> verify_tables >> validate_quality

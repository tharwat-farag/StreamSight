"""DAG 5: Manual controlled backfill planning workflow with date-range validation."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from airflow import DAG
from airflow.models.param import Param
from airflow.operators.python import PythonOperator

from streamsight_common import (
    DEFAULT_TASK_ARGS,
    plan_backfill_report,
    task_failure_callback,
    validate_backfill_range,
)

_DEFAULT_DATE = (datetime.now(timezone.utc) - timedelta(days=1)).strftime("%Y-%m-%d")


def _validate_dates(**context):
    params = context.get("params") or {}
    return validate_backfill_range(
        str(params.get("start_date", _DEFAULT_DATE)),
        str(params.get("end_date", _DEFAULT_DATE)),
    )


def _plan_backfill(**context):
    ti = context["ti"]
    params = context.get("params") or {}
    date_range = ti.xcom_pull(task_ids="validate_date_range")
    return plan_backfill_report(date_range, dry_run=bool(params.get("dry_run", True)))


with DAG(
    dag_id="streamsight_backfill_workflow",
    description="Manual controlled backfill planning with date validation and dry-run safety.",
    start_date=datetime(2026, 12, 1, tzinfo=timezone.utc),
    schedule=None,
    catchup=False,
    max_active_runs=1,
    params={
        "start_date": Param(_DEFAULT_DATE, type="string", description="UTC start date (YYYY-MM-DD)"),
        "end_date": Param(_DEFAULT_DATE, type="string", description="UTC end date (YYYY-MM-DD)"),
        "dry_run": Param(True, type="boolean", description="Planning-only dry-run mode."),
    },
    default_args={**DEFAULT_TASK_ARGS, "retries": 1, "on_failure_callback": task_failure_callback},
    tags=["streamsight", "backfill", "manual", "day6"],
) as dag:
    validate_dates = PythonOperator(
        task_id="validate_date_range",
        python_callable=_validate_dates,
    )
    plan_backfill = PythonOperator(
        task_id="plan_backfill_report",
        python_callable=_plan_backfill,
    )

    validate_dates >> plan_backfill

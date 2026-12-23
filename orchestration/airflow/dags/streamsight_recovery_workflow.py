"""DAG 4: Controlled, manual-only recovery inspection and dry-run replay workflow."""

from __future__ import annotations

from datetime import datetime, timezone

from airflow import DAG
from airflow.models.param import Param
from airflow.operators.python import PythonOperator

from streamsight_common import (
    DEFAULT_TASK_ARGS,
    execute_recovery_replay,
    inspect_failed_ingestion_state,
    plan_recovery_report,
    run_dlq_monitoring,
    task_failure_callback,
)


def _classify_failures(**context):
    ti = context["ti"]
    dlq_report = ti.xcom_pull(task_ids="inspect_dlq_topics_readonly")
    idem_report = ti.xcom_pull(task_ids="inspect_idempotency_state")
    return plan_recovery_report(dlq_report, idem_report)


def _run_replay_gate(**context):
    ti = context["ti"]
    recovery_report = ti.xcom_pull(task_ids="classify_failures")
    params = context.get("params") or {}
    dry_run = bool(params.get("dry_run", True))
    target_topic = str(params.get("target_topic", "telemetry.logs"))
    replay_reason = str(params.get("replay_reason", "airflow_recovery_workflow"))
    return execute_recovery_replay(
        recovery_report,
        dry_run=dry_run,
        target_topic=target_topic,
        replay_reason=replay_reason,
    )


with DAG(
    dag_id="streamsight_recovery_workflow",
    description="Manual-only recovery inspection, failure classification, and dry-run replay gate.",
    start_date=datetime(2026, 12, 1, tzinfo=timezone.utc),
    schedule=None,
    catchup=False,
    max_active_runs=1,
    params={
        "dry_run": Param(True, type="boolean", description="Must remain True for safe dry-run mode."),
        "target_topic": Param("telemetry.logs", type="string"),
        "replay_reason": Param("airflow_recovery_workflow", type="string"),
    },
    default_args={**DEFAULT_TASK_ARGS, "retries": 1, "on_failure_callback": task_failure_callback},
    tags=["streamsight", "recovery", "manual", "day6"],
) as dag:
    inspect_dlq = PythonOperator(
        task_id="inspect_dlq_topics_readonly",
        python_callable=run_dlq_monitoring,
        op_kwargs={"fail_on_non_empty": False},
    )
    inspect_idem = PythonOperator(
        task_id="inspect_idempotency_state",
        python_callable=inspect_failed_ingestion_state,
    )
    classify = PythonOperator(
        task_id="classify_failures",
        python_callable=_classify_failures,
    )
    replay_gate = PythonOperator(
        task_id="dry_run_recovery_gate",
        python_callable=_run_replay_gate,
    )

    [inspect_dlq, inspect_idem] >> classify >> replay_gate

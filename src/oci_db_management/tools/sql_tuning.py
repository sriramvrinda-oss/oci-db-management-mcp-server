"""Tools for SqlTuningClient — SQL tuning advisor workflows.

Workflow:
  1. start_sql_tuning_task(sql_ids=[...]) — kick off analysis, returns task_id
  2. list_sql_tuning_advisor_tasks()      — poll until status=COMPLETED
  3. list_sql_tuning_findings(task_id)    — which SQL has recommendations?
  4. list_sql_tuning_recommendations(task_id, sql_object_id) — the actual advice
  5. get_sql_execution_plan(task_id, sql_object_id, "ORIGINAL"|"IMPROVED") — plan diff
"""
import oci


def start_sql_tuning_task(
    client: oci.database_management.SqlTuningClient,
    managed_database_id: str,
    task_name: str,
    password_secret_id: str,
    sql_ids: list = None,
    hours_ago: float = None,
    scope: str = "COMPREHENSIVE",
    time_limit_minutes: int = 30,
) -> dict:
    """
    Start a SQL Tuning Advisor task.

    Credentials: password_secret_id is the vault secret OCID holding the DB admin password.

    SQL selection (pick one):
      - sql_ids: list of SQL IDs to analyze (pulled from AWR by the advisor)
      - hours_ago: analyze top SQL from the last N hours of AWR
      - neither: analyze current cursor cache contents

    scope: LIMITED (fast, stats + profiles) or COMPREHENSIVE (full, includes index advice).
    Returns the task_id — poll list_sql_tuning_advisor_tasks() until status=COMPLETED.
    """
    import datetime

    cred = oci.database_management.models.SqlTuningTaskSecretCredentialDetails(
        username='ADMIN',
        role='NORMAL',
        password_secret_id=password_secret_id,
    )

    kwargs = dict(
        task_name=task_name,
        credential_details=cred,
        scope=scope,
        total_time_limit_in_minutes=time_limit_minutes,
    )

    if not sql_ids:
        raise ValueError(
            "sql_ids is required. Get SQL IDs from get_cursor_cache() or by parsing "
            "the 'SQL Id' column in the get_awr_report() output, then pass them here."
        )

    now = datetime.datetime.now(datetime.timezone.utc)
    window_hours = hours_ago if hours_ago is not None else 24
    kwargs['time_started'] = now - datetime.timedelta(hours=window_hours)
    kwargs['time_ended'] = now
    kwargs['sql_details'] = [
        oci.database_management.models.SqlTuningTaskSqlDetail(sql_id=sid)
        for sid in sql_ids
    ]

    task_details = oci.database_management.models.StartSqlTuningTaskDetails(**kwargs)

    response = client.start_sql_tuning_task(
        managed_database_id=managed_database_id,
        start_sql_tuning_task_details=task_details,
    )
    task_id = response.data.sql_tuning_task_id
    return {
        "sql_tuning_advisor_task_id": task_id,
        "task_name": task_name,
        "scope": scope,
        "sql_ids_analyzed": sql_ids if sql_ids else (f"AWR last {hours_ago}h" if hours_ago else "cursor cache"),
        "note": f"Poll list_sql_tuning_advisor_tasks() until status=COMPLETED, then call list_sql_tuning_findings(task_id={task_id})",
    }


def list_sql_tuning_advisor_tasks(
    client: oci.database_management.SqlTuningClient,
    managed_database_id: str,
) -> list[dict]:
    """List SQL tuning advisor tasks — use to poll for COMPLETED status."""
    result = client.list_sql_tuning_advisor_tasks(managed_database_id=managed_database_id)
    return [
        {
            "task_id": t.sql_tuning_advisor_task_id,
            "name": t.name,
            "status": getattr(t, "task_status", None),
            "time_created": str(getattr(t, "time_created", "")),
            "time_execution_started": str(getattr(t, "time_execution_started", "")),
            "time_execution_ended": str(getattr(t, "time_execution_ended", "")),
            "sql_count": getattr(t, "total_sql_statements", None),
            "recommendation_count": getattr(t, "recommendation_count", None),
        }
        for t in result.data.items
    ]


def get_sql_tuning_advisor_task_summary_report(
    client: oci.database_management.SqlTuningClient,
    managed_database_id: str,
    sql_tuning_advisor_task_id: int,
) -> dict:
    """High-level summary: how many SQL statements have findings, what types."""
    result = client.get_sql_tuning_advisor_task_summary_report(
        managed_database_id=managed_database_id,
        sql_tuning_advisor_task_id=sql_tuning_advisor_task_id,
    )
    r = result.data
    return {
        "task_info": {
            "id": getattr(r.task_info, "id", None),
            "name": getattr(r.task_info, "name", None),
            "status": getattr(r.task_info, "status", None),
        },
        "statistics": {
            "finding_counts": getattr(r.statistics, "finding_counts", {}),
            "index_counts": getattr(r.statistics, "index_counts", {}),
        },
    }


def list_sql_tuning_findings(
    client: oci.database_management.SqlTuningClient,
    managed_database_id: str,
    sql_tuning_advisor_task_id: int,
    finding_filter: str = "none",
) -> list[dict]:
    """
    Which SQL statements have findings and what types.
    finding_filter: none (all), FINDINGS, NOFINDINGS, ERRORS, PROFILES, INDICES, STATS, RESTRUCTURE
    Use to get sql_object_id and execution_id for list_sql_tuning_recommendations().
    """
    result = client.list_sql_tuning_advisor_task_findings(
        managed_database_id=managed_database_id,
        sql_tuning_advisor_task_id=sql_tuning_advisor_task_id,
        finding_filter=finding_filter,
    )
    return [
        {
            "sql_key": f.sql_key,
            "sql_object_id": f.sql_tuning_advisor_task_object_id,
            "execution_id": f.sql_tuning_advisor_task_object_execution_id,
            "sql_text": (f.sql_text or "")[:200],
            "parsing_schema": f.parsing_schema,
            "db_time_benefit": f.db_time_benefit,
            "per_execution_percentage": f.per_execution_percentage,
            "is_stats_finding_present": f.is_stats_finding_present,
            "is_index_finding_present": f.is_index_finding_present,
            "is_sql_profile_finding_present": f.is_sql_profile_finding_present,
            "is_restructure_sql_finding_present": f.is_restructure_sql_finding_present,
            "is_error_finding_present": f.is_error_finding_present,
        }
        for f in result.data.items
    ]


def list_sql_tuning_recommendations(
    client: oci.database_management.SqlTuningClient,
    managed_database_id: str,
    sql_tuning_advisor_task_id: int,
    sql_object_id: int,
    execution_id: int,
) -> list[dict]:
    """
    Full recommendations for a specific SQL — the actual advice text.
    recommendation_type: STATISTICS, INDEX, SQL_PROFILE, RESTRUCTURE_SQL, ALTERNATIVE_PLANS
    benefit: estimated % improvement in DB time.

    Get sql_object_id and execution_id from list_sql_tuning_findings().
    """
    result = client.list_sql_tuning_advisor_task_recommendations(
        managed_database_id=managed_database_id,
        sql_tuning_advisor_task_id=sql_tuning_advisor_task_id,
        sql_object_id=sql_object_id,
        execution_id=execution_id,
    )
    return [
        {
            "recommendation_key": getattr(r, "recommendation_key", None),
            "recommendation_type": getattr(r, "recommendation_type", None),
            "finding": getattr(r, "finding", None),
            "recommendation": getattr(r, "recommendation", None),
            "rationale": getattr(r, "rationale", None),
            "benefit": getattr(r, "benefit", None),
        }
        for r in result.data.items
    ]


def get_sql_execution_plan(
    client: oci.database_management.SqlTuningClient,
    managed_database_id: str,
    sql_tuning_advisor_task_id: int,
    sql_object_id: int,
    attribute: str = "ORIGINAL",
) -> dict:
    """
    SQL execution plan — ORIGINAL (current) or IMPROVED (with profile/index applied).
    Compare to see what the optimizer would do differently.
    """
    result = client.get_sql_execution_plan(
        managed_database_id=managed_database_id,
        sql_tuning_advisor_task_id=sql_tuning_advisor_task_id,
        sql_object_id=sql_object_id,
        attribute=attribute,
    )
    return {
        "attribute": attribute,
        "plan": [
            {
                "operation": step.operation,
                "options": getattr(step, "options", None),
                "object_name": getattr(step, "object_name", None),
                "cost": getattr(step, "cost", None),
                "cardinality": getattr(step, "cardinality", None),
                "bytes": getattr(step, "bytes", None),
            }
            for step in result.data.items
        ]
    }

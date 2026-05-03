"""Tools for DB Management Jobs — create, run, and monitor SQL jobs via DBM."""
from typing import Optional
import oci


def create_sql_job(
    client: oci.database_management.DbManagementClient,
    name: str,
    compartment_id: str,
    managed_database_id: str,
    sql_text: str,
    named_credential_id: str,
    sql_type: str = "PLSQL",
    schedule_type: str = "IMMEDIATE",
    description: Optional[str] = None,
) -> dict:
    """Create a SQL job targeting a managed database.

    Args:
        sql_type: PLSQL (anonymous BEGIN/END blocks), DML (INSERT/UPDATE/DELETE), QUERY (SELECT), DDL
        schedule_type: IMMEDIATE (run now) or LATER (requires Object Storage result_location)
        named_credential_id: required for ADB SHARED; must be USER_PRINCIPAL scope
    """
    details = oci.database_management.models.CreateSqlJobDetails(
        name=name,
        compartment_id=compartment_id,
        managed_database_id=managed_database_id,
        named_credential_id=named_credential_id,
        sql_text=sql_text,
        sql_type=sql_type,
        operation_type='EXECUTE_SQL',
        schedule_type=schedule_type,
        description=description,
    )

    job = client.create_job(create_job_details=details).data
    return _job_to_dict(job)


def get_job(
    client: oci.database_management.DbManagementClient,
    job_id: str,
) -> dict:
    """Get current state and details of a job."""
    job = client.get_job(job_id=job_id).data
    return _job_to_dict(job)


def list_jobs(
    client: oci.database_management.DbManagementClient,
    compartment_id: str,
    managed_database_id: Optional[str] = None,
    lifecycle_state: Optional[str] = None,
) -> list[dict]:
    """List jobs in a compartment, optionally filtered by database or state."""
    kwargs = {"compartment_id": compartment_id}
    if managed_database_id:
        kwargs["managed_database_id"] = managed_database_id
    if lifecycle_state:
        kwargs["lifecycle_state"] = lifecycle_state

    result = client.list_jobs(**kwargs)
    return [_job_summary_to_dict(j) for j in result.data.items]


def list_job_runs(
    client: oci.database_management.DbManagementClient,
    compartment_id: str,
    job_id: Optional[str] = None,
    managed_database_id: Optional[str] = None,
) -> list[dict]:
    """List execution history for jobs. Filter by job_id or managed_database_id."""
    kwargs = {"compartment_id": compartment_id}
    if job_id:
        kwargs["job_id"] = job_id
    if managed_database_id:
        kwargs["managed_database_id"] = managed_database_id

    result = client.list_job_runs(**kwargs)
    return [_job_run_to_dict(r) for r in result.data.items]


def get_job_run(
    client: oci.database_management.DbManagementClient,
    job_run_id: str,
) -> dict:
    """Get details of a specific job execution, including error messages."""
    run = client.get_job_run(job_run_id=job_run_id).data
    return _job_run_to_dict(run)


# ── helpers ──────────────────────────────────────────────────────────────────

def _job_to_dict(job) -> dict:
    return {
        "id": job.id,
        "name": job.name,
        "job_type": job.job_type,
        "lifecycle_state": job.lifecycle_state,
        "compartment_id": job.compartment_id,
        "managed_database_id": getattr(job, "managed_database_id", None),
        "schedule_type": getattr(job, "schedule_type", None),
        "sql_text": getattr(job, "sql_text", None),
        "sql_type": getattr(job, "sql_type", None),
        "description": getattr(job, "description", None),
        "time_created": str(getattr(job, "time_created", "")),
        "time_updated": str(getattr(job, "time_updated", "")),
    }


def _job_summary_to_dict(job) -> dict:
    return {
        "id": job.id,
        "name": job.name,
        "job_type": job.job_type,
        "lifecycle_state": job.lifecycle_state,
        "schedule_type": getattr(job, "schedule_type", None),
        "time_created": str(getattr(job, "time_created", "")),
    }


def _job_run_to_dict(run) -> dict:
    return {
        "id": run.id,
        "job_id": run.job_id,
        "job_name": getattr(run, "job_name", None),
        "managed_database_id": getattr(run, "managed_database_id", None),
        "managed_database_name": getattr(run, "managed_database_name", None),
        "run_status": run.run_status,
        "time_submitted": str(getattr(run, "time_submitted", "")),
        "time_updated": str(getattr(run, "time_updated", "")),
        "error_message": getattr(run, "error_message", None),
    }

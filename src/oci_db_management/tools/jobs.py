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
    result_namespace: Optional[str] = None,
    result_bucket_name: Optional[str] = None,
    result_object_prefix: Optional[str] = None,
) -> dict:
    """Create a SQL job targeting a managed database.

    Args:
        sql_type: PLSQL (anonymous BEGIN/END blocks), DML (INSERT/UPDATE/DELETE), QUERY (SELECT), DDL
        schedule_type: IMMEDIATE (run now) or LATER (requires Object Storage result_location)
        named_credential_id: required for ADB SHARED; must be USER_PRINCIPAL scope
        result_namespace: Object Storage namespace — REQUIRED when sql_type='QUERY'.
                          Retrieve via get_object_storage_namespace().
        result_bucket_name: Object Storage bucket name — REQUIRED when sql_type='QUERY'.
                            DBM writes SELECT results here as a CSV file.
        result_object_prefix: Optional prefix for the result object name (default: job name).
                              Results will be stored at <prefix>/<job_run_id>.csv
    """
    result_location = None
    if sql_type == "QUERY":
        if not result_namespace or not result_bucket_name:
            return {
                "error": (
                    "QUERY jobs require Object Storage for results. "
                    "Provide result_namespace and result_bucket_name. "
                    "Call get_object_storage_namespace() to retrieve your tenancy namespace."
                )
            }
        result_location = oci.database_management.models.ObjectStorageSqlJobResultLocation(
            namespace_name=result_namespace,
            bucket_name=result_bucket_name,
            object_name_prefix=result_object_prefix or name,
        )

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
        result_location=result_location,
    )

    job = client.create_job(create_job_details=details).data
    result = _job_to_dict(job)
    if result_location:
        result["result_location"] = {
            "namespace": result_namespace,
            "bucket": result_bucket_name,
            "prefix": result_object_prefix or name,
            "note": "After the job SUCCEEDS, call get_query_job_results to read the CSV.",
        }
    return result


def get_object_storage_namespace(
    os_client: oci.object_storage.ObjectStorageClient,
) -> dict:
    """Return the Object Storage namespace for this tenancy.

    The namespace is required for all Object Storage operations (listing, downloading).
    It is a short string like 'axcdefgh1234' unique to your tenancy.
    """
    namespace = os_client.get_namespace().data
    return {
        "namespace": namespace,
        "note": "Use this namespace in create_sql_job (result_namespace) and get_query_job_results.",
    }


def get_query_job_results(
    os_client: oci.object_storage.ObjectStorageClient,
    namespace: str,
    bucket_name: str,
    object_prefix: str,
    max_rows: int = 500,
) -> dict:
    """Download and return the CSV results of a completed QUERY job from Object Storage.

    DBM writes SELECT results to: <bucket>/<object_prefix>/<job_run_id>.csv
    Use object_prefix matching what was passed to create_sql_job (result_object_prefix or job name).

    Args:
        namespace:     Object Storage namespace (from get_object_storage_namespace)
        bucket_name:   Bucket where DBM wrote results
        object_prefix: Prefix used when the job was created (result_object_prefix or job name)
        max_rows:      Maximum rows to return (default 500 — trim large results)
    """
    # List objects under the prefix to find the result file
    list_result = os_client.list_objects(
        namespace_name=namespace,
        bucket_name=bucket_name,
        prefix=object_prefix,
    ).data

    objects = list_result.objects
    if not objects:
        return {
            "error": (
                f"No result files found in bucket '{bucket_name}' with prefix '{object_prefix}'. "
                "Check that the job completed successfully and the prefix matches what was used in create_sql_job."
            ),
            "bucket": bucket_name,
            "prefix_searched": object_prefix,
        }

    # Take the most recent object (sort by name — DBM names include timestamps)
    target = sorted(objects, key=lambda o: o.name)[-1]
    object_name = target.name

    # Download the content
    get_result = os_client.get_object(
        namespace_name=namespace,
        bucket_name=bucket_name,
        object_name=object_name,
    )
    raw = get_result.data.content.decode("utf-8", errors="replace")

    # Parse CSV and cap rows
    lines = raw.splitlines()
    total_lines = len(lines)
    truncated = total_lines > max_rows + 1  # +1 for header
    displayed = lines[:max_rows + 1]

    return {
        "object_name": object_name,
        "bucket": bucket_name,
        "total_lines": total_lines,
        "truncated": truncated,
        "max_rows_returned": max_rows,
        "content": "\n".join(displayed),
        "note": (
            f"Showing {min(max_rows, total_lines - 1)} of {total_lines - 1} rows. "
            "Increase max_rows or download the full object from OCI Console."
            if truncated else f"All {total_lines - 1} rows returned."
        ),
    }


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


def create_awr_snapshot(
    client: oci.database_management.DbManagementClient,
    compartment_id: str,
    managed_database_id: str,
    named_credential_id: str,
    snap_label: str = "snap",
) -> dict:
    """
    Create an AWR snapshot via DBMS_SCHEDULER — ADB-compatible workaround.

    Direct DBMS_WORKLOAD_REPOSITORY.CREATE_SNAPSHOT() hangs indefinitely when
    called from a DBM PLSQL job on ADB Shared (the DBM job execution context
    blocks the call).  Wrapping the call in DBMS_SCHEDULER.CREATE_JOB bypasses
    this: the DBM job returns immediately after registering the scheduler job;
    the scheduler runs DBMS_WORKLOAD_REPOSITORY.CREATE_SNAPSHOT() independently
    inside the database.

    Returns the DBM job registration status. The new snapshot will appear in
    list_awr_snapshots approximately 30-60 seconds after this call returns
    SUCCEEDED.

    Args:
        snap_label: short prefix for the scheduler job name (default "snap").
                    Use "pre" / "post" to distinguish bookmarks.
    """
    import time
    from datetime import datetime, timezone

    ts = datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S')
    scheduler_job = f'SNAP_{snap_label.upper()}_{ts}'
    dbm_job_name  = f'awr_{snap_label}_{ts}'

    # Use doubled-quote style (no q'[...]') for maximum compatibility
    registration_sql = f"""
DECLARE
BEGIN
    BEGIN DBMS_SCHEDULER.DROP_JOB('{scheduler_job}', force => TRUE); EXCEPTION WHEN OTHERS THEN NULL; END;
    DBMS_SCHEDULER.CREATE_JOB(
        job_name   => '{scheduler_job}',
        job_type   => 'PLSQL_BLOCK',
        job_action => 'BEGIN DBMS_WORKLOAD_REPOSITORY.CREATE_SNAPSHOT(); END;',
        start_date => SYSTIMESTAMP,
        enabled    => TRUE,
        auto_drop  => TRUE
    );
END;
""".strip()

    details = oci.database_management.models.CreateSqlJobDetails(
        name=dbm_job_name,
        compartment_id=compartment_id,
        managed_database_id=managed_database_id,
        named_credential_id=named_credential_id,
        sql_text=registration_sql,
        sql_type='PLSQL',
        operation_type='EXECUTE_SQL',
        schedule_type='IMMEDIATE',
        description=f'AWR snapshot bookmark via DBMS_SCHEDULER ({snap_label})',
    )

    job = client.create_job(create_job_details=details).data
    job_id = job.id

    # Poll for registration job completion (should be fast — just registers a scheduler job)
    for attempt in range(15):
        time.sleep(4)
        runs = client.list_job_runs(compartment_id=compartment_id, job_id=job_id).data.items
        if runs:
            run = client.get_job_run(job_run_id=runs[0].id).data
            status = run.run_status
            if status in ('SUCCEEDED', 'COMPLETED', 'FAILED'):
                err = getattr(run, 'error_message', None)
                return {
                    "dbm_job_id": job_id,
                    "dbm_job_name": dbm_job_name,
                    "scheduler_job_name": scheduler_job,
                    "registration_status": status,
                    "error_message": err,
                    "note": (
                        f"Scheduler job '{scheduler_job}' registered. "
                        "Wait 30-60s then call list_awr_snapshots to see the new snapshot."
                        if status in ('SUCCEEDED', 'COMPLETED')
                        else f"Registration failed — {err or 'check DBM job run for details'}"
                    ),
                }

    return {
        "dbm_job_id": job_id,
        "dbm_job_name": dbm_job_name,
        "scheduler_job_name": scheduler_job,
        "registration_status": "POLLING_TIMEOUT",
        "note": "Registration job did not complete within 60s. Call get_job_run with the dbm_job_id to check status.",
    }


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

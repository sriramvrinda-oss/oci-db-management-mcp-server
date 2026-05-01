"""Performance tools — fleet health summary, job execution history."""
from __future__ import annotations
import datetime
import oci


def get_fleet_summary(
    client: oci.database_management.DbManagementClient,
    compartment_id: str,
    hours_ago: float = 1,
) -> dict:
    """
    Fleet inventory and health summary: DB count by type, managed vs unmanaged.
    Answers: how many databases am I managing and what types are they?
    """
    now = datetime.datetime.now(datetime.timezone.utc)
    start = now - datetime.timedelta(hours=hours_ago)

    fleet = client.get_database_fleet_health_metrics(
        compare_baseline_time=start.strftime('%Y-%m-%dT%H:%M:%S.000Z'),
        compare_target_time=now.strftime('%Y-%m-%dT%H:%M:%S.000Z'),
        compartment_id=compartment_id,
    ).data

    inventory = []
    total = 0
    for inv in (fleet.fleet_summary.inventory or []):
        count = inv.inventory_count
        total += count
        inventory.append({
            "type": inv.database_type,
            "subtype": inv.database_sub_type,
            "deployment": inv.deployment_type,
            "count": count,
        })

    return {
        "total_managed_databases": total,
        "breakdown": inventory,
    }


def get_job_execution_history(
    client: oci.database_management.DbManagementClient,
    compartment_id: str,
    managed_database_id: str = None,
) -> dict:
    """
    Job execution history across the fleet or for a specific database.
    Answers: what jobs ran today? Did any fail?
    """
    kwargs = {"compartment_id": compartment_id}
    if managed_database_id:
        kwargs["managed_database_id"] = managed_database_id

    execs = client.list_job_executions(**kwargs).data.items

    succeeded = [e for e in execs if e.status == 'SUCCEEDED']
    failed    = [e for e in execs if e.status == 'FAILED']
    other     = [e for e in execs if e.status not in ('SUCCEEDED', 'FAILED')]

    def _fmt(e):
        return {
            "job_name": e.job_name,
            "status": e.status,
            "database": getattr(e, 'managed_database_name', None),
            "time": str(e.time_created),
        }

    verdict = "All jobs succeeded." if not failed else f"{len(failed)} job(s) failed — review errors."

    return {
        "total": len(execs),
        "succeeded": len(succeeded),
        "failed": len(failed),
        "verdict": verdict,
        "executions": [_fmt(e) for e in execs],
    }

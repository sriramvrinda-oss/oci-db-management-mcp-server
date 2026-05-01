"""Tools for DbManagementClient — list, get, and manage databases."""
from typing import Any
import oci


def list_managed_databases(client: oci.database_management.DbManagementClient, compartment_id: str) -> list[dict]:
    """List all managed databases in a compartment."""
    result = client.list_managed_databases(compartment_id=compartment_id)
    return [
        {
            "id": db.id,
            "name": db.name,
            "type": db.database_type,
            "subtype": db.database_sub_type,
            "compartment_id": db.compartment_id,
        }
        for db in result.data.items
    ]


def get_managed_database(client: oci.database_management.DbManagementClient, managed_database_id: str) -> dict:
    """Get details of a specific managed database."""
    db = client.get_managed_database(managed_database_id=managed_database_id).data
    return {
        "id": db.id,
        "name": db.name,
        "type": db.database_type,
        "subtype": db.database_sub_type,
        "compartment_id": db.compartment_id,
        "db_version": getattr(db, "db_version", None),
        "is_cluster": getattr(db, "is_cluster", None),
        "time_created": str(getattr(db, "time_created", "")),
    }


def list_database_parameters(
    client: oci.database_management.DbManagementClient,
    managed_database_id: str,
    source: str = "CURRENT",
) -> list[dict]:
    """List initialization parameters for a managed database."""
    result = client.list_database_parameters(
        managed_database_id=managed_database_id,
        source=source,
    )
    return [
        {
            "name": p.name,
            "value": p.value,
            "description": getattr(p, "description", ""),
            "is_default": getattr(p, "is_default", None),
            "is_modified": getattr(p, "is_modified", None),
        }
        for p in result.data.items
    ]


def summarize_managed_database_availability_metrics(
    client: oci.database_management.DbManagementClient,
    managed_database_id: str,
    start_time: str,
    end_time: str,
) -> list[dict]:
    """Get availability metrics for a managed database."""
    result = client.summarize_managed_database_availability_metrics(
        managed_database_id=managed_database_id,
        start_time=start_time,
        end_time=end_time,
    )
    return [
        {
            "name": m.header.name,
            "dimensions": getattr(m.header, "dimensions", {}),
            "datapoints": [{"timestamp": str(d.timestamp), "value": d.value} for d in m.data],
        }
        for m in result.data.items
    ]

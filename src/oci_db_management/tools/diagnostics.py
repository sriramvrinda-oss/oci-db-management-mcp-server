"""Diagnostics tools — AWR, wait events, load, parameter changes, cursor cache.

All time-based tools accept hours_ago rather than raw snapshot IDs so callers
don't need to know AWR internals. Snap ID lookup is handled internally.

Client routing:
  - Alert logs      : DiagnosabilityClient
  - Everything else : DbManagementClient  (AWR lives here, NOT DiagnosabilityClient)
"""
from __future__ import annotations
import datetime
import oci


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _now_and_ago(hours: float):
    now = datetime.datetime.now(datetime.timezone.utc)
    return now, now - datetime.timedelta(hours=hours)


def _get_primary_awr_db(client: oci.database_management.DbManagementClient,
                         managed_database_id: str):
    """Return the first AWR DB that is not a SEED/template database."""
    dbs = client.list_awr_dbs(managed_database_id=managed_database_id).data.items
    for db in dbs:
        if 'SEED' not in (db.db_name or '').upper():
            return db
    return dbs[0] if dbs else None


def _snap_range(client, managed_database_id, awr_db_id, start, end):
    """Return (begin_snap_id, end_snap_id) covering the window, or (None, None)."""
    snaps = client.list_awr_db_snapshots(
        managed_database_id=managed_database_id,
        awr_db_id=awr_db_id,
        time_greater_than_or_equal_to=start,
        time_less_than_or_equal_to=end,
    ).data.items
    if not snaps:
        return None, None
    ids = [s.snapshot_id for s in snaps]
    return min(ids), max(ids)


# ---------------------------------------------------------------------------
# Alert logs  (DiagnosabilityClient)
# ---------------------------------------------------------------------------

def list_alert_logs(
    client: oci.database_management.DiagnosabilityClient,
    managed_database_id: str,
    level_filter: str = "IMPORTANT",
    limit: int = 50,
) -> list[dict]:
    result = client.list_alert_logs(
        managed_database_id=managed_database_id,
        level_filter=level_filter,
        limit=limit,
    )
    return [
        {"message": log.message, "level": log.level, "timestamp": str(log.timestamp)}
        for log in result.data.items
    ]


# ---------------------------------------------------------------------------
# AWR inventory
# ---------------------------------------------------------------------------

def list_awr_dbs(
    client: oci.database_management.DbManagementClient,
    managed_database_id: str,
) -> list[dict]:
    result = client.list_awr_dbs(managed_database_id=managed_database_id)
    return [
        {"awr_db_id": db.awr_db_id, "db_name": db.db_name,
         "snapshot_count": getattr(db, "snapshot_count", 0)}
        for db in result.data.items
    ]


def list_awr_snapshots(
    client: oci.database_management.DbManagementClient,
    managed_database_id: str,
    hours_ago: float = 24,
) -> list[dict]:
    now, start = _now_and_ago(hours_ago)
    awr_db = _get_primary_awr_db(client, managed_database_id)
    if not awr_db:
        return []
    snaps = client.list_awr_db_snapshots(
        managed_database_id=managed_database_id,
        awr_db_id=awr_db.awr_db_id,
        time_greater_than_or_equal_to=start,
        time_less_than_or_equal_to=now,
    ).data.items
    return [
        {"snapshot_id": s.snapshot_id,
         "time_begin": str(s.time_begin),
         "time_end": str(s.time_end)}
        for s in snaps
    ]


# ---------------------------------------------------------------------------
# Top wait events
# ---------------------------------------------------------------------------

def get_top_wait_events(
    client: oci.database_management.DbManagementClient,
    managed_database_id: str,
    hours_ago: float = 1,
    top_n: int = 10,
) -> dict:
    """
    Top wait events for the last N hours with a plain-English verdict.
    Answers: what is the database waiting on?
    """
    now, start = _now_and_ago(hours_ago)
    awr_db = _get_primary_awr_db(client, managed_database_id)
    if not awr_db:
        return {"error": "No AWR data found for this database."}

    waits = client.summarize_awr_db_top_wait_events(
        managed_database_id=managed_database_id,
        awr_db_id=awr_db.awr_db_id,
        time_greater_than_or_equal_to=start,
        time_less_than_or_equal_to=now,
    ).data.items

    events = [
        {
            "rank": i + 1,
            "event": w.name,
            "waits_per_sec": round(w.waits_per_sec, 1),
            "avg_wait_ms": round(w.avg_wait_time_per_sec / 1000, 1),
        }
        for i, w in enumerate(waits[:top_n])
        if w.waits_per_sec > 0
    ]

    verdict = "Database is idle — no significant wait events in this window."
    if events:
        top = events[0]["event"].lower()
        if any(x in top for x in ["cpu", "on cpu", "resmgr:cpu"]):
            verdict = "CPU-bound: top wait is CPU — consider query optimization or scale-up."
        elif any(x in top for x in ["physical read", "flash cache", "multiblock"]):
            verdict = "I/O-bound: top waits are storage reads — cold cache or full-scan activity."
        elif any(x in top for x in ["log file sync", "log file parallel write"]):
            verdict = "Commit-bound: redo log waits — high commit rate or slow storage."
        elif any(x in top for x in ["lock", "enq:", "latch"]):
            verdict = "Contention: lock or latch waits — check concurrent DML."
        else:
            verdict = f"Top wait: '{events[0]['event']}' — pull an AWR report for full context."

    return {
        "window": f"Last {hours_ago}h ({start.strftime('%H:%M')}–{now.strftime('%H:%M')} UTC)",
        "top_wait_events": events,
        "verdict": verdict,
    }


# ---------------------------------------------------------------------------
# DB load (CPU vs I/O)
# ---------------------------------------------------------------------------

def get_db_load(
    client: oci.database_management.DbManagementClient,
    managed_database_id: str,
    hours_ago: float = 1,
) -> dict:
    """
    Headline load stats: DB time, CPU%, I/O%, physical reads, commits.
    Answers: is the database busy? CPU-bound or I/O-bound?
    """
    now, start = _now_and_ago(hours_ago)
    awr_db = _get_primary_awr_db(client, managed_database_id)
    if not awr_db:
        return {"error": "No AWR data found for this database."}

    stats = client.summarize_awr_db_sysstats(
        managed_database_id=managed_database_id,
        awr_db_id=awr_db.awr_db_id,
        name=['DB time', 'CPU used by this session',
              'physical reads', 'user commits', 'redo size'],
        time_greater_than_or_equal_to=start,
        time_less_than_or_equal_to=now,
    ).data.items

    m = {s.name: (s.avg_value or 0) for s in stats}
    db_time = m.get('DB time', 0)
    cpu     = m.get('CPU used by this session', 0)
    reads   = m.get('physical reads', 0)
    commits = m.get('user commits', 0)

    cpu_pct = round(cpu / db_time * 100, 1) if db_time else 0
    io_pct  = round((db_time - cpu) / db_time * 100, 1) if db_time else 0

    if db_time == 0:
        verdict = "Database is idle — no DB time recorded in this window."
    elif cpu_pct > 60:
        verdict = f"CPU-bound ({cpu_pct}% of DB time is CPU). Consider query tuning or compute scale-up."
    elif io_pct > 60:
        verdict = f"I/O-bound ({io_pct}% of DB time is I/O wait). Check for full scans or cold cache."
    else:
        verdict = f"Balanced — {cpu_pct}% CPU, {io_pct}% I/O wait."

    return {
        "window": f"Last {hours_ago}h ({start.strftime('%H:%M')}–{now.strftime('%H:%M')} UTC)",
        "db_time": round(db_time, 1),
        "cpu_pct_of_db_time": cpu_pct,
        "io_pct_of_db_time": io_pct,
        "physical_reads_per_sec": round(reads, 1),
        "commits_per_sec": round(commits, 2),
        "verdict": verdict,
    }


# ---------------------------------------------------------------------------
# AWR report
# ---------------------------------------------------------------------------

def get_awr_report(
    client: oci.database_management.DbManagementClient,
    managed_database_id: str,
    hours_ago: float = 1,
    report_format: str = "TEXT",
) -> dict:
    """
    AWR report for the last N hours. Snap range resolved automatically.
    Answers: give me a full performance report for this time window.
    """
    now, start = _now_and_ago(hours_ago)
    awr_db = _get_primary_awr_db(client, managed_database_id)
    if not awr_db:
        return {"error": "No AWR data found."}

    begin_snap, end_snap = _snap_range(
        client, managed_database_id, awr_db.awr_db_id, start, now)
    if begin_snap is None:
        return {"error": f"No AWR snapshots found in the last {hours_ago}h."}

    report = client.get_awr_db_report(
        managed_database_id=managed_database_id,
        awr_db_id=awr_db.awr_db_id,
        begin_sn_id_greater_than_or_equal_to=begin_snap,
        end_sn_id_less_than_or_equal_to=end_snap,
        report_format=report_format,
    ).data
    return {
        "awr_db_name": awr_db.db_name,
        "begin_snap_id": begin_snap,
        "end_snap_id": end_snap,
        "window": f"{start.strftime('%Y-%m-%d %H:%M')} – {now.strftime('%H:%M')} UTC",
        "report": getattr(report, 'content', ''),
    }


# ---------------------------------------------------------------------------
# Parameter changes
# ---------------------------------------------------------------------------

def get_parameter_changes(
    client: oci.database_management.DbManagementClient,
    managed_database_id: str,
    hours_ago: float = 24,
) -> dict:
    """
    DB parameter changes between AWR snapshots in the last N hours.
    Answers: did anyone run ALTER SYSTEM recently?
    """
    now, start = _now_and_ago(hours_ago)
    awr_db = _get_primary_awr_db(client, managed_database_id)
    if not awr_db:
        return {"error": "No AWR data found."}

    try:
        changes = client.summarize_awr_db_parameter_changes(
            managed_database_id=managed_database_id,
            awr_db_id=awr_db.awr_db_id,
            name='%',
            time_greater_than_or_equal_to=start,
            time_less_than_or_equal_to=now,
        ).data.items
    except Exception as e:
        return {"error": str(e)}

    result = [
        {
            "parameter": c.name,
            "begin_value": getattr(c, 'begin_value', None),
            "end_value": getattr(c, 'end_value', None),
            "snapshot_id": getattr(c, 'snapshot_id', None),
        }
        for c in changes
    ]

    return {
        "window": f"Last {hours_ago}h",
        "summary": (f"No parameter changes detected in the last {hours_ago}h."
                    if not result
                    else f"{len(result)} parameter change(s) detected."),
        "changes": result,
    }


# ---------------------------------------------------------------------------
# Cursor cache
# ---------------------------------------------------------------------------

def get_cursor_cache(
    client: oci.database_management.DbManagementClient,
    managed_database_id: str,
) -> list[dict]:
    """
    SQL statements currently in the shared pool cursor cache.
    Answers: what SQL is the database running right now?
    """
    stmts = client.list_cursor_cache_statements(
        managed_database_id=managed_database_id,
    ).data.items
    return [
        {
            "sql_id": s.sql_id,
            "schema": getattr(s, 'schema', None),
            "sql_text": (getattr(s, 'sql_text', '') or '')[:200],
        }
        for s in stmts
    ]

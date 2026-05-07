"""OCI DB Management MCP Server — main entrypoint."""
import json
from mcp.server import Server
from mcp.server.stdio import stdio_server
from mcp import types

from .auth import (
    get_config,
    get_db_management_client,
    get_diagnosability_client,
    get_sql_tuning_client,
    get_identity_client,
    get_object_storage_client,
)
from .tools import managed_databases, diagnostics, sql_tuning, performance, jobs, addm

# ---------------------------------------------------------------------------
# Server init
# ---------------------------------------------------------------------------

app = Server("oci-db-management")

_config = None
_db_mgmt = None
_diag = None
_sql = None
_identity = None
_object_storage = None


def _clients():
    global _config, _db_mgmt, _diag, _sql, _identity, _object_storage
    if _config is None:
        _config = get_config()
        _db_mgmt         = get_db_management_client(_config)
        _diag            = get_diagnosability_client(_config)
        _sql             = get_sql_tuning_client(_config)
        _identity        = get_identity_client(_config)
        _object_storage  = get_object_storage_client(_config)
    return _config, _db_mgmt, _diag, _sql, _identity, _object_storage


# ---------------------------------------------------------------------------
# Tool registry
# ---------------------------------------------------------------------------

@app.list_tools()
async def list_tools() -> list[types.Tool]:
    return [

        # ── Fleet & Managed Databases ─────────────────────────────────────────
        types.Tool(
            name="get_fleet_summary",
            description=(
                "Fleet health summary: how many databases are under OCI DB Management, "
                "broken down by type (ADB, Cloud RAC, Cloud SIDB, External). "
                "Use for: 'how many databases am I managing?', 'show me my fleet'."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "compartment_id": {"type": "string", "description": "OCID of the compartment"},
                },
                "required": ["compartment_id"],
            },
        ),
        types.Tool(
            name="list_managed_databases",
            description=(
                "List all managed databases enrolled in OCI DB Management. "
                "Returns name, type, subtype, and OCID for each database."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "compartment_id": {"type": "string"}
                },
                "required": ["compartment_id"],
            },
        ),
        types.Tool(
            name="get_managed_database",
            description="Get detailed information about a specific managed database.",
            inputSchema={
                "type": "object",
                "properties": {
                    "managed_database_id": {"type": "string", "description": "OCID of the managed database"}
                },
                "required": ["managed_database_id"],
            },
        ),

        # ── Performance / AWR ─────────────────────────────────────────────────
        types.Tool(
            name="get_db_load",
            description=(
                "DB load summary for the last N hours: DB time, CPU%, I/O%, "
                "physical reads/sec, commits/sec, and a verdict (idle / CPU-bound / I/O-bound). "
                "Use for: 'is the database busy?', 'is it CPU or I/O bound?', "
                "'how loaded was it this morning?'."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "managed_database_id": {"type": "string"},
                    "hours_ago": {"type": "number", "default": 1,
                                  "description": "How many hours back to look (default 1)"},
                },
                "required": ["managed_database_id"],
            },
        ),
        types.Tool(
            name="get_top_wait_events",
            description=(
                "Top wait events for the last N hours with a plain-English verdict. "
                "Use for: 'what is the database waiting on?', 'why is it slow?', "
                "'is there contention?'."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "managed_database_id": {"type": "string"},
                    "hours_ago": {"type": "number", "default": 1},
                    "top_n": {"type": "integer", "default": 10},
                },
                "required": ["managed_database_id"],
            },
        ),
        types.Tool(
            name="get_awr_report",
            description=(
                "Generate an AWR performance report for the last N hours. "
                "Snapshot range is resolved automatically — no snap IDs needed. "
                "Use for: 'give me a performance report', 'what happened between 1am and 2am?', "
                "'pull AWR for the last 2 hours'."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "managed_database_id": {"type": "string"},
                    "hours_ago": {"type": "number", "default": 1,
                                  "description": "How many hours back to cover (default 1)"},
                    "report_format": {"type": "string", "default": "TEXT",
                                      "enum": ["TEXT", "HTML"]},
                },
                "required": ["managed_database_id"],
            },
        ),
        types.Tool(
            name="list_awr_snapshots",
            description=(
                "List available AWR snapshots with their time ranges. "
                "Use to understand what time windows have performance data."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "managed_database_id": {"type": "string"},
                    "hours_ago": {"type": "number", "default": 24},
                },
                "required": ["managed_database_id"],
            },
        ),

        types.Tool(
            name="get_top_wait_events_by_snap",
            description=(
                "Top wait events bounded by explicit AWR snapshot IDs — use this for "
                "workload-window diagnostics when snap IDs are known. "
                "Detects row lock contention (enq: TX) and parse pressure (cursor: pin S) automatically. "
                "Use for: 'what was the database waiting on during the workload?', "
                "'show me the wait profile between snap 70 and 72'."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "managed_database_id": {"type": "string"},
                    "begin_snap_id": {"type": "integer", "description": "Opening snapshot ID (inclusive)"},
                    "end_snap_id":   {"type": "integer", "description": "Closing snapshot ID (inclusive)"},
                    "top_n": {"type": "integer", "default": 10},
                },
                "required": ["managed_database_id", "begin_snap_id", "end_snap_id"],
            },
        ),
        types.Tool(
            name="get_awr_report_by_snap",
            description=(
                "AWR report for an explicit snapshot range. Use when snap IDs are known "
                "(e.g. from a controlled workload run). Returns full AWR text or HTML. "
                "Use for: 'give me the AWR for snaps 70–72', 'workload performance report'."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "managed_database_id": {"type": "string"},
                    "begin_snap_id":  {"type": "integer"},
                    "end_snap_id":    {"type": "integer"},
                    "report_format":  {"type": "string", "default": "TEXT",
                                       "enum": ["TEXT", "HTML"]},
                },
                "required": ["managed_database_id", "begin_snap_id", "end_snap_id"],
            },
        ),
        types.Tool(
            name="get_awr_sql_report",
            description=(
                "Per-SQL AWR report for a specific SQL_ID over a snapshot range. "
                "Shows execution statistics, wait profile, and plan for that SQL alone. "
                "Get sql_id from the AWR report's Top SQL section. "
                "Use for: 'drill into this SQL ID', 'what was this query doing during the workload?'."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "managed_database_id": {"type": "string"},
                    "sql_id":         {"type": "string", "description": "Oracle SQL_ID (13-char hash)"},
                    "begin_snap_id":  {"type": "integer"},
                    "end_snap_id":    {"type": "integer"},
                    "report_format":  {"type": "string", "default": "TEXT",
                                       "enum": ["TEXT", "HTML"]},
                },
                "required": ["managed_database_id", "sql_id", "begin_snap_id", "end_snap_id"],
            },
        ),
        types.Tool(
            name="run_addm",
            description=(
                "Run a historic ADDM analysis over an AWR snapshot range. "
                "Returns task status and findings inline when COMPLETED. "
                "Findings include top performance problems, impact %, and recommendations. "
                "Use for: 'run ADDM for this window', 'what were the top findings during the workload?'."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "managed_database_id": {"type": "string"},
                    "begin_snap_id": {"type": "integer"},
                    "end_snap_id":   {"type": "integer"},
                },
                "required": ["managed_database_id", "begin_snap_id", "end_snap_id"],
            },
        ),
        types.Tool(
            name="list_addm_tasks",
            description=(
                "List ADDM tasks for a database. Use to poll for task completion "
                "after run_addm(), or to find existing ADDM analyses."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "managed_database_id": {"type": "string"},
                    "hours_ago": {"type": "number", "default": 24},
                },
                "required": ["managed_database_id"],
            },
        ),

        # ── Configuration & Changes ───────────────────────────────────────────
        types.Tool(
            name="get_parameter_changes",
            description=(
                "DB parameter changes detected between AWR snapshots in the last N hours. "
                "Use for: 'did anyone change the database config?', "
                "'what ALTER SYSTEM commands ran recently?'."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "managed_database_id": {"type": "string"},
                    "hours_ago": {"type": "number", "default": 24},
                },
                "required": ["managed_database_id"],
            },
        ),
        types.Tool(
            name="list_database_parameters",
            description=(
                "List current initialization parameters for a managed database. "
                "Use for: 'what are the memory settings?', 'show optimizer parameters'."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "managed_database_id": {"type": "string"},
                    "source": {"type": "string", "default": "CURRENT",
                               "enum": ["CURRENT", "SPFILE"]},
                },
                "required": ["managed_database_id"],
            },
        ),

        # ── SQL ───────────────────────────────────────────────────────────────
        types.Tool(
            name="get_cursor_cache",
            description=(
                "SQL statements currently in the shared pool cursor cache. "
                "Use for: 'what SQL is running right now?', 'show me live queries'."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "managed_database_id": {"type": "string"},
                },
                "required": ["managed_database_id"],
            },
        ),
        types.Tool(
            name="start_sql_tuning_task",
            description=(
                "Start a SQL Tuning Advisor task against specific SQL IDs or the cursor cache. "
                "Returns a task_id — poll list_sql_tuning_tasks until status=COMPLETED, "
                "then call list_sql_tuning_findings. "
                "Use for: 'tune this SQL', 'analyze slow queries', 'get index recommendations'."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "managed_database_id": {"type": "string"},
                    "task_name": {"type": "string", "description": "Name for this tuning task"},
                    "password_secret_id": {"type": "string",
                                           "description": "OCID of vault secret holding the DB admin password"},
                    "sql_ids": {
                        "type": "array", "items": {"type": "string"},
                        "description": "Specific SQL IDs to analyze. Omit to use hours_ago or cursor cache.",
                    },
                    "hours_ago": {"type": "number",
                                  "description": "Analyze top AWR SQL from the last N hours. Alternative to sql_ids."},
                    "scope": {"type": "string", "default": "COMPREHENSIVE",
                              "enum": ["LIMITED", "COMPREHENSIVE"],
                              "description": "LIMITED=fast (stats+profile); COMPREHENSIVE=full (includes index advice)"},
                    "time_limit_minutes": {"type": "integer", "default": 30},
                },
                "required": ["managed_database_id", "task_name", "password_secret_id", "sql_ids"],
            },
        ),
        types.Tool(
            name="list_sql_tuning_tasks",
            description=(
                "List SQL Tuning Advisor tasks — use to poll for COMPLETED status after "
                "start_sql_tuning_task. Shows task name, status, and SQL count."
            ),
            inputSchema={
                "type": "object",
                "properties": {"managed_database_id": {"type": "string"}},
                "required": ["managed_database_id"],
            },
        ),
        types.Tool(
            name="get_sql_tuning_summary",
            description="Summary report of a SQL Tuning Advisor task — count of findings by type.",
            inputSchema={
                "type": "object",
                "properties": {
                    "managed_database_id": {"type": "string"},
                    "sql_tuning_advisor_task_id": {"type": "integer"},
                },
                "required": ["managed_database_id", "sql_tuning_advisor_task_id"],
            },
        ),
        types.Tool(
            name="list_sql_tuning_findings",
            description=(
                "Which SQL statements have tuning findings and what types "
                "(stats, index, SQL profile, restructure). Returns sql_object_id "
                "needed for list_sql_tuning_recommendations."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "managed_database_id": {"type": "string"},
                    "sql_tuning_advisor_task_id": {"type": "integer"},
                    "finding_filter": {"type": "string", "default": "none",
                                       "enum": ["none", "FINDINGS", "NOFINDINGS",
                                                "ERRORS", "PROFILES", "INDICES",
                                                "STATS", "RESTRUCTURE"]},
                },
                "required": ["managed_database_id", "sql_tuning_advisor_task_id"],
            },
        ),
        types.Tool(
            name="list_sql_tuning_recommendations",
            description=(
                "Full recommendation text for a specific SQL — the actual advice: "
                "CREATE INDEX, SQL Profile, GATHER STATS, rewrite suggestion, "
                "with estimated % benefit. This is the actionable output of the advisor. "
                "Get sql_object_id and execution_id from list_sql_tuning_findings first."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "managed_database_id": {"type": "string"},
                    "sql_tuning_advisor_task_id": {"type": "integer"},
                    "sql_object_id": {"type": "integer"},
                    "execution_id": {"type": "integer"},
                },
                "required": ["managed_database_id", "sql_tuning_advisor_task_id", "sql_object_id", "execution_id"],
            },
        ),

        # ── Alert Logs ────────────────────────────────────────────────────────
        types.Tool(
            name="list_alert_logs",
            description=(
                "List alert log entries for a managed database. "
                "Use for: 'any errors in the alert log?', 'show me recent warnings'."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "managed_database_id": {"type": "string"},
                    "level_filter": {"type": "string", "default": "IMPORTANT",
                                     "enum": ["CRITICAL", "SEVERE", "IMPORTANT",
                                              "NORMAL", "ALL"]},
                    "limit": {"type": "integer", "default": 50},
                },
                "required": ["managed_database_id"],
            },
        ),

        # ── Jobs ──────────────────────────────────────────────────────────────
        types.Tool(
            name="get_job_execution_history",
            description=(
                "Job execution history across the fleet or for a specific database. "
                "Use for: 'what jobs ran today?', 'did any jobs fail?', "
                "'show me job history for DBMDEMO'."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "compartment_id": {"type": "string"},
                    "managed_database_id": {"type": "string",
                                            "description": "Optional — omit for fleet-wide history"},
                },
                "required": ["compartment_id"],
            },
        ),
        types.Tool(
            name="create_sql_job",
            description=(
                "Create a SQL job via DB Management to run SQL or PL/SQL on a managed database. "
                "No direct DB connectivity needed — DBM handles authentication via named credential. "
                "Use sql_type=PLSQL for anonymous PL/SQL blocks (BEGIN...END), DML for INSERT/UPDATE/DELETE, "
                "DDL for CREATE/DROP/ALTER, QUERY for SELECT statements. "
                "IMPORTANT: QUERY jobs require Object Storage for results — provide result_namespace "
                "and result_bucket_name (call get_object_storage_namespace first). "
                "After a QUERY job succeeds, call get_query_job_results to read the CSV output. "
                "Use schedule_type=IMMEDIATE to run once now."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "name": {"type": "string"},
                    "compartment_id": {"type": "string"},
                    "managed_database_id": {"type": "string"},
                    "named_credential_id": {"type": "string",
                                            "description": "OCID of DBM named credential (USER_PRINCIPAL scope)"},
                    "sql_text": {"type": "string"},
                    "sql_type": {"type": "string", "default": "PLSQL",
                                 "enum": ["PLSQL", "DML", "QUERY", "DDL"]},
                    "schedule_type": {"type": "string", "default": "IMMEDIATE",
                                      "enum": ["IMMEDIATE", "LATER"]},
                    "description": {"type": "string"},
                    "result_namespace": {
                        "type": "string",
                        "description": (
                            "Object Storage namespace — REQUIRED for QUERY jobs. "
                            "Retrieve via get_object_storage_namespace()."
                        ),
                    },
                    "result_bucket_name": {
                        "type": "string",
                        "description": "Object Storage bucket name — REQUIRED for QUERY jobs. DBM writes SELECT results here as CSV.",
                    },
                    "result_object_prefix": {
                        "type": "string",
                        "description": "Optional prefix for the result object name (defaults to job name). Use this value when calling get_query_job_results.",
                    },
                },
                "required": ["name", "compartment_id", "managed_database_id",
                             "named_credential_id", "sql_text"],
            },
        ),
        types.Tool(
            name="get_object_storage_namespace",
            description=(
                "Return the Object Storage namespace for this OCI tenancy. "
                "The namespace is a short string required for all Object Storage operations. "
                "Call this before create_sql_job with sql_type=QUERY to obtain the result_namespace value."
            ),
            inputSchema={"type": "object", "properties": {}},
        ),
        types.Tool(
            name="get_query_job_results",
            description=(
                "Download and return the CSV results of a completed QUERY-type DBM job from Object Storage. "
                "DBM writes SELECT results to <bucket>/<object_prefix>/<job_run_id>.csv after the job succeeds. "
                "Use the same object_prefix that was passed to create_sql_job (result_object_prefix or job name). "
                "Use for: 'show me the query results', 'what did the SELECT return?', 'read the job output'."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "namespace": {"type": "string",
                                  "description": "Object Storage namespace (from get_object_storage_namespace)"},
                    "bucket_name": {"type": "string",
                                    "description": "Bucket where DBM wrote results"},
                    "object_prefix": {"type": "string",
                                      "description": "Prefix used in create_sql_job (result_object_prefix or job name)"},
                    "max_rows": {"type": "integer", "default": 500,
                                 "description": "Maximum rows to return (default 500)"},
                },
                "required": ["namespace", "bucket_name", "object_prefix"],
            },
        ),
        types.Tool(
            name="get_job",
            description="Get current state and details of a DB Management job.",
            inputSchema={
                "type": "object",
                "properties": {"job_id": {"type": "string"}},
                "required": ["job_id"],
            },
        ),
        types.Tool(
            name="list_jobs",
            description="List DB Management jobs in a compartment.",
            inputSchema={
                "type": "object",
                "properties": {
                    "compartment_id": {"type": "string"},
                    "managed_database_id": {"type": "string"},
                    "lifecycle_state": {"type": "string", "enum": ["ACTIVE", "INACTIVE"]},
                },
                "required": ["compartment_id"],
            },
        ),
        types.Tool(
            name="list_job_runs",
            description="List execution runs for DB Management jobs. Shows run status and errors.",
            inputSchema={
                "type": "object",
                "properties": {
                    "compartment_id": {"type": "string"},
                    "job_id": {"type": "string"},
                    "managed_database_id": {"type": "string"},
                },
                "required": ["compartment_id"],
            },
        ),
        types.Tool(
            name="get_job_run",
            description="Get details of a specific job run, including error messages on failure.",
            inputSchema={
                "type": "object",
                "properties": {"job_run_id": {"type": "string"}},
                "required": ["job_run_id"],
            },
        ),
        types.Tool(
            name="create_awr_snapshot",
            description=(
                "Create an AWR snapshot on an Autonomous Database via DBMS_SCHEDULER — "
                "the ADB-compatible workaround (direct DBMS_WORKLOAD_REPOSITORY.CREATE_SNAPSHOT() "
                "hangs in a DBM job context). Registers a lightweight scheduler job that calls "
                "CREATE_SNAPSHOT inside the DB. The new snapshot appears in list_awr_snapshots "
                "~30-60s after this returns SUCCEEDED. "
                "Use for: 'take a snapshot now', 'create an AWR bookmark', "
                "'start the diagnostic window', 'close the diagnostic window'."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "compartment_id": {"type": "string"},
                    "managed_database_id": {"type": "string"},
                    "named_credential_id": {"type": "string",
                                            "description": "OCID of DBM named credential (USER_PRINCIPAL scope)"},
                    "snap_label": {"type": "string", "default": "snap",
                                   "description": "Label for this snapshot bookmark: 'pre', 'post', or 'snap'"},
                },
                "required": ["compartment_id", "managed_database_id", "named_credential_id"],
            },
        ),

        # ── Identity / Setup ──────────────────────────────────────────────────
        types.Tool(
            name="get_tenancy_info",
            description="Get OCI tenancy name, OCID, and home region. Confirms credentials are valid.",
            inputSchema={"type": "object", "properties": {}},
        ),
        types.Tool(
            name="list_compartments",
            description="List all active compartments in the tenancy.",
            inputSchema={"type": "object", "properties": {}},
        ),
    ]


# ---------------------------------------------------------------------------
# Tool execution
# ---------------------------------------------------------------------------

@app.call_tool()
async def call_tool(name: str, arguments: dict) -> list[types.TextContent]:
    config, db_mgmt, diag, sql, identity, object_storage = _clients()

    try:
        # ── Fleet & Managed Databases ─────────────────────────────────────────
        if name == "get_fleet_summary":
            result = performance.get_fleet_summary(
                db_mgmt,
                compartment_id=arguments["compartment_id"],
                hours_ago=arguments.get("hours_ago", 1),
            )

        elif name == "list_managed_databases":
            result = managed_databases.list_managed_databases(db_mgmt, arguments["compartment_id"])

        elif name == "get_managed_database":
            result = managed_databases.get_managed_database(db_mgmt, arguments["managed_database_id"])

        # ── Performance / AWR ─────────────────────────────────────────────────
        elif name == "get_db_load":
            result = diagnostics.get_db_load(
                db_mgmt,
                managed_database_id=arguments["managed_database_id"],
                hours_ago=arguments.get("hours_ago", 1),
            )

        elif name == "get_top_wait_events":
            result = diagnostics.get_top_wait_events(
                db_mgmt,
                managed_database_id=arguments["managed_database_id"],
                hours_ago=arguments.get("hours_ago", 1),
                top_n=arguments.get("top_n", 10),
            )

        elif name == "get_awr_report":
            result = diagnostics.get_awr_report(
                db_mgmt,
                managed_database_id=arguments["managed_database_id"],
                hours_ago=arguments.get("hours_ago", 1),
                report_format=arguments.get("report_format", "TEXT"),
            )

        elif name == "list_awr_snapshots":
            result = diagnostics.list_awr_snapshots(
                db_mgmt,
                managed_database_id=arguments["managed_database_id"],
                hours_ago=arguments.get("hours_ago", 24),
            )

        elif name == "get_top_wait_events_by_snap":
            result = diagnostics.get_top_wait_events_by_snap(
                db_mgmt,
                managed_database_id=arguments["managed_database_id"],
                begin_snap_id=arguments["begin_snap_id"],
                end_snap_id=arguments["end_snap_id"],
                top_n=arguments.get("top_n", 10),
            )

        elif name == "get_awr_report_by_snap":
            result = diagnostics.get_awr_report_by_snap(
                db_mgmt,
                managed_database_id=arguments["managed_database_id"],
                begin_snap_id=arguments["begin_snap_id"],
                end_snap_id=arguments["end_snap_id"],
                report_format=arguments.get("report_format", "TEXT"),
            )

        elif name == "get_awr_sql_report":
            result = diagnostics.get_awr_sql_report(
                db_mgmt,
                managed_database_id=arguments["managed_database_id"],
                sql_id=arguments["sql_id"],
                begin_snap_id=arguments["begin_snap_id"],
                end_snap_id=arguments["end_snap_id"],
                report_format=arguments.get("report_format", "TEXT"),
            )

        elif name == "run_addm":
            result = addm.run_addm(
                db_mgmt,
                managed_database_id=arguments["managed_database_id"],
                begin_snap_id=arguments["begin_snap_id"],
                end_snap_id=arguments["end_snap_id"],
            )

        elif name == "list_addm_tasks":
            result = addm.list_addm_tasks(
                db_mgmt,
                managed_database_id=arguments["managed_database_id"],
                hours_ago=arguments.get("hours_ago", 24),
            )

        # ── Configuration & Changes ───────────────────────────────────────────
        elif name == "get_parameter_changes":
            result = diagnostics.get_parameter_changes(
                db_mgmt,
                managed_database_id=arguments["managed_database_id"],
                hours_ago=arguments.get("hours_ago", 24),
            )

        elif name == "list_database_parameters":
            result = managed_databases.list_database_parameters(
                db_mgmt,
                arguments["managed_database_id"],
                arguments.get("source", "CURRENT"),
            )

        # ── SQL ───────────────────────────────────────────────────────────────
        elif name == "get_cursor_cache":
            result = diagnostics.get_cursor_cache(db_mgmt, arguments["managed_database_id"])

        elif name == "start_sql_tuning_task":
            result = sql_tuning.start_sql_tuning_task(
                sql,
                managed_database_id=arguments["managed_database_id"],
                task_name=arguments["task_name"],
                password_secret_id=arguments["password_secret_id"],
                sql_ids=arguments.get("sql_ids"),
                hours_ago=arguments.get("hours_ago"),
                scope=arguments.get("scope", "COMPREHENSIVE"),
                time_limit_minutes=arguments.get("time_limit_minutes", 30),
            )

        elif name == "list_sql_tuning_tasks":
            result = sql_tuning.list_sql_tuning_advisor_tasks(sql, arguments["managed_database_id"])

        elif name == "get_sql_tuning_summary":
            result = sql_tuning.get_sql_tuning_advisor_task_summary_report(
                sql,
                arguments["managed_database_id"],
                arguments["sql_tuning_advisor_task_id"],
            )

        elif name == "list_sql_tuning_findings":
            result = sql_tuning.list_sql_tuning_findings(
                sql,
                arguments["managed_database_id"],
                arguments["sql_tuning_advisor_task_id"],
                arguments.get("finding_filter", "none"),
            )

        elif name == "list_sql_tuning_recommendations":
            result = sql_tuning.list_sql_tuning_recommendations(
                sql,
                arguments["managed_database_id"],
                arguments["sql_tuning_advisor_task_id"],
                arguments["sql_object_id"],
                arguments["execution_id"],
            )

        # ── Alert Logs ────────────────────────────────────────────────────────
        elif name == "list_alert_logs":
            result = diagnostics.list_alert_logs(
                diag,
                arguments["managed_database_id"],
                arguments.get("level_filter", "IMPORTANT"),
                arguments.get("limit", 50),
            )

        # ── Jobs ──────────────────────────────────────────────────────────────
        elif name == "get_job_execution_history":
            result = performance.get_job_execution_history(
                db_mgmt,
                compartment_id=arguments["compartment_id"],
                managed_database_id=arguments.get("managed_database_id"),
            )

        elif name == "create_sql_job":
            result = jobs.create_sql_job(
                db_mgmt,
                name=arguments["name"],
                compartment_id=arguments["compartment_id"],
                managed_database_id=arguments["managed_database_id"],
                named_credential_id=arguments["named_credential_id"],
                sql_text=arguments["sql_text"],
                sql_type=arguments.get("sql_type", "PLSQL"),
                schedule_type=arguments.get("schedule_type", "IMMEDIATE"),
                description=arguments.get("description"),
                result_namespace=arguments.get("result_namespace"),
                result_bucket_name=arguments.get("result_bucket_name"),
                result_object_prefix=arguments.get("result_object_prefix"),
            )

        elif name == "get_object_storage_namespace":
            result = jobs.get_object_storage_namespace(object_storage)

        elif name == "get_query_job_results":
            result = jobs.get_query_job_results(
                object_storage,
                namespace=arguments["namespace"],
                bucket_name=arguments["bucket_name"],
                object_prefix=arguments["object_prefix"],
                max_rows=arguments.get("max_rows", 500),
            )

        elif name == "get_job":
            result = jobs.get_job(db_mgmt, arguments["job_id"])

        elif name == "list_jobs":
            result = jobs.list_jobs(
                db_mgmt,
                compartment_id=arguments["compartment_id"],
                managed_database_id=arguments.get("managed_database_id"),
                lifecycle_state=arguments.get("lifecycle_state"),
            )

        elif name == "list_job_runs":
            result = jobs.list_job_runs(
                db_mgmt,
                compartment_id=arguments["compartment_id"],
                job_id=arguments.get("job_id"),
                managed_database_id=arguments.get("managed_database_id"),
            )

        elif name == "get_job_run":
            result = jobs.get_job_run(db_mgmt, arguments["job_run_id"])

        elif name == "create_awr_snapshot":
            result = jobs.create_awr_snapshot(
                db_mgmt,
                compartment_id=arguments["compartment_id"],
                managed_database_id=arguments["managed_database_id"],
                named_credential_id=arguments["named_credential_id"],
                snap_label=arguments.get("snap_label", "snap"),
            )

        # ── Identity ──────────────────────────────────────────────────────────
        elif name == "get_tenancy_info":
            tenancy = identity.get_tenancy(config["tenancy"]).data
            result = {
                "name": tenancy.name,
                "id": tenancy.id,
                "home_region": tenancy.home_region_key,
            }

        elif name == "list_compartments":
            compartments = identity.list_compartments(
                compartment_id=config["tenancy"],
                compartment_id_in_subtree=True,
                lifecycle_state="ACTIVE",
            ).data
            result = [{"id": c.id, "name": c.name} for c in compartments]

        else:
            result = {"error": f"Unknown tool: {name}"}

    except Exception as e:
        result = {"error": str(e)}

    return [types.TextContent(type="text", text=json.dumps(result, indent=2))]


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def main():
    import asyncio
    asyncio.run(stdio_server(app))


if __name__ == "__main__":
    main()

# Demo Script — OCI DB Management with Claude

A structured set of prompts and expected responses for live demos or recorded walkthroughs.
Each prompt is written as a first-time user would naturally say it.

---

## ACT 1 — Getting Connected

**Prompt 1 — The entry point**
> "I have an Oracle Autonomous Database on OCI and I want to use Claude to monitor and manage it. How do I get started?"

*Triggers: oci-setup*
Expected: SDK check, config validation, tenancy confirmation, list compartments + managed databases.

---

**Prompt 2 — Start the server**
> "My OCI credentials are working. Now start the database management server."

*Triggers: oci-dbm-server*
Expected: MCP server started, 24 tools available, confirmation message.

---

## ACT 2 — Onboarding a New ADB

**Prompt 3 — Commission entry**
> "I want to create a new Autonomous Database and enable Database Management on it. I haven't created it yet."

*Triggers: oci-dbm-commission → grill phase*
Expected: Phase 1-4 questions, gotchas surfaced (port 1522, two IAM statements, ECPU, full service name), validation summary.

**Prompt 4 — Grill answers (user supplies)**
- Tenancy/compartment OCIDs
- Vault exists with key
- VCN + private subnet + CIDR
- DBM Private Endpoint OCID
- Security list: port 1522 rule present (or needs adding)
- DB name: MYDB, workload: OLTP, ECPU x2, 1TB, TLS-only
- ADMIN password ready for vault

**Prompt 5 — Go-ahead**
> "Everything looks good. Go ahead."

*Triggers: oci-dbm-network → oci-dbm-vault → oci-dbm-provision → oci-dbm-enable*
Expected: Step-by-step execution with confirmation between each, final commissioning report with `databasePorts=[1522]`.

---

## ACT 3 — "What's Wrong With My Database?"

**Prompt 6 — Triage**
> "What is DBMDEMO waiting on right now?"

*Triggers: oci-dbm-diagnose → parallel: list_alert_logs + get_top_wait_events + get_db_load*
Expected: Plain-English triage — idle/CPU-bound/I/O-bound verdict, top waits listed, next step offered.

---

**Prompt 7 — Drill into load**
> "Is the database CPU-bound or I/O-bound? Show me the last 2 hours."

*Triggers: oci-dbm-diagnose → get_db_load(hours_ago=2)*
Expected:
```
I/O-bound — 100% of DB time is I/O wait.
Physical reads: 2.0/sec. Commits: 0.
Verdict: Check for full scans or cold buffer cache.
```

---

**Prompt 8 — Configuration audit**
> "Did anyone change the database configuration in the last 24 hours?"

*Triggers: get_parameter_changes(hours_ago=24)*
Expected: "No parameter changes detected" or table of changed parameters with before/after values.

---

**Prompt 9 — Full performance report**
> "Give me an AWR performance report for the last hour."

*Triggers: get_awr_report(hours_ago=1, report_format='TEXT')*
Expected: AWR report content with top SQL, system stats, wait event details.

---

## ACT 4 — Fleet View

**Prompt 10 — Fleet inventory**
> "How many databases am I managing? Show me a breakdown."

*Triggers: oci-dbm-performance → get_fleet_summary + list_managed_databases*
Expected: Table by type/subtype/deployment with counts. 10 databases, breakdown by Cloud RAC/SIDB/External/ADB.

---

**Prompt 11 — Operational health**
> "Did any database jobs fail today?"

*Triggers: get_job_execution_history*
Expected: "All jobs succeeded" or list of failed jobs with names and times.

---

## ACT 5 — Running SQL

**Prompt 12 — Create a job**
> "Run this SQL on DBMDEMO: INSERT INTO sales_data (product, region, amount) SELECT 'Widget', 'US_WEST', 999 FROM dual"

*Triggers: oci-dbm-jobs → create_sql_job(IMMEDIATE)*
Expected: Job created, ID returned. "I'll monitor this — it takes ~40 minutes on ADB. I'll report when it completes."

---

**Prompt 13 — Check history**
> "What jobs ran on DBMDEMO recently? Did any fail?"

*Triggers: get_job_execution_history(managed_database_id=DBMDEMO)*
Expected: Table of jobs with status, timing, verdict.

---

## ACT 6 — SQL Tuning

**Prompt 14 — Entry**
> "I have some slow queries on DBMDEMO. Can you tune them?"

*Triggers: oci-dbm-sql-tuning*
Expected: Explanation of workflow — need SQL IDs first.

---

**Prompt 15 — Get SQL IDs**
> "What SQL is currently in the database's memory?"

*Triggers: get_cursor_cache*
Expected: List of SQL IDs with schema and first 200 chars of SQL text.

---

**Prompt 16 — Start tuning**
> "Tune SQL ID bsql_cartesian — it's a slow cross-join query."

*Triggers: start_sql_tuning_task(sql_ids=['<id>'], scope='COMPREHENSIVE')*
Expected: Task ID returned. "Tuning in progress — usually completes in 1-2 minutes."

---

**Prompt 17 — Get recommendations**
> "What did the tuning advisor find?"

*Triggers: list_sql_tuning_findings → list_sql_tuning_recommendations*
Expected:
```
SQL: <id> — cartesian join on sales_data

Recommendations:
  INDEX       CREATE INDEX idx_sales_region ON sales_data(region, amount)
              Estimated benefit: 42% reduction in DB time

  STATISTICS  DBMS_STATS.GATHER_TABLE_STATS('ADMIN','SALES_DATA')
              Optimizer has stale statistics

  SQL_PROFILE Accept SQL Profile for automatic plan correction
              Estimated benefit: 38%
```

---

## Key Gotchas to Highlight in Demo

These are the moments that resonate with an Oracle DBA audience:

1. **Port 1522 not 1521** — "I bet half the room has seen this timeout before."
2. **Two IAM statements** — "The second one is what everyone forgets."
3. **False-positive DBM state** — "The Console says ENABLED. Jobs fail. Here's why."
4. **COMPLETED not SUCCEEDED** — "Every script that only polls for SUCCEEDED misses it."
5. **Full service name** — "Short name silently fails. Always use connection_strings.medium."
6. **USER_PRINCIPAL named cred** — "RESOURCE_PRINCIPAL passes validation. Falls over at job creation."

---

## One-Liner Value Statements

For transitions in a demo or talk:

- "This isn't a chatbot layered on top of a database. It's a structured workflow engine that happens to speak English."
- "The MCP server is the translator. The skills are the institutional knowledge. Claude is the conductor."
- "Every gotcha we hit building this is now baked in, so the next person doesn't have to hit it."
- "You don't need to know what AWR stands for to get an AWR insight."

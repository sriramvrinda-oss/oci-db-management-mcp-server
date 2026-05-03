# From "I have an Oracle ADB" to AI-Driven Database Management in One Conversation
## How we built an MCP server + Claude skill chain that turns natural language into OCI DB Management workflows

---

## The Opening Prompt

Everything starts with one sentence from a new user:

> *"I have an Oracle Autonomous Database on OCI and I want to use Claude to manage and monitor it. How do I get started?"*

That's it. No OCID. No SDK knowledge. No awareness of what MCP is. Just intent.

What follows is a guided journey through credential setup, network validation, vault configuration, ADB provisioning, and DBM enablement — ending with an Oracle Autonomous Database fully enrolled in OCI Database Management, ready for diagnostics, SQL jobs, and performance analysis.

This post documents that journey: the architecture, the skill chain, the real failures we hit along the way, and what the end state looks like.

---

## What We Built

An **OCI DB Management MCP server** — a Model Context Protocol server that wraps the OCI Python SDK — paired with a set of **Claude skills** that know how to drive it.

The result: Claude becomes a natural language interface to Oracle's Database Management service. You don't write scripts. You ask questions.

```
You:    "I want to create a new Autonomous Database and enable Database Management on it."
Claude: Validates prerequisites → provisions ADB → creates vault secret →
        updates IAM policy → enables DIAGNOSTICS_AND_MANAGEMENT via PE →
        confirms databasePorts=[1522]
```

### The Stack

```
Claude (natural language layer)
  └─ MCP Server (oci-db-management-mcp-server)
       └─ OCI Python SDK
            └─ OCI Database Management APIs
                 └─ Your Autonomous Database
```

The MCP server exposes **24 tools** covering fleet inventory, AWR performance analysis, wait event diagnostics, parameter change detection, SQL Tuning Advisor, DB Management Jobs, and identity/compartment access.

---

## The Skill Chain

Rather than one monolithic prompt, we built a chain of focused skills — each doing one thing well, passing context forward to the next.

```
oci-setup
  └─ oci-dbm-server         (starts the MCP server)
       └─ oci-dbm-commission (orchestrator — grills the user, then runs:)
            ├─ oci-dbm-network    (validates PE + security list TCP 1522)
            ├─ oci-dbm-vault      (creates vault secret + IAM policies)
            ├─ oci-dbm-provision  (creates ADB — skipped if exists)
            └─ oci-dbm-enable     (enables DBM via feature API)
```

Operational skills for diagnostics, performance, jobs, and SQL tuning are in active development and will ship as v1.1.

---

## The Journey: Prompt by Prompt

### Step 1 — `oci-setup`

**What a new user asks:**
> "I have an Oracle ADB on OCI and want Claude to manage it. How do I get started?"

**What this skill checks:**
- Is `~/.oci/config` present and valid?
- Does `import oci` work? Is the SDK version recent enough?
- Can Claude reach the tenancy? (calls `get_tenancy`)
- What compartments and managed databases already exist?

**Why it matters:** Everything downstream — the MCP server, every DBM API call — requires valid OCI credentials. Catching a missing profile or wrong region here saves hours of debugging cryptic 401 errors later.

---

### Step 2 — `oci-dbm-server`

**What a user asks after setup passes:**
> "Now start the database management server."

Starts the MCP server locally and wires all 24 DBM tools into Claude's tool context. After this step, Claude can call OCI Database Management APIs directly from the conversation.

---

### Step 3 — `oci-dbm-commission`

**What a user asks:**
> "I want to enable Database Management on a new ADB. I haven't created it yet."

Before running a single API call, `oci-dbm-commission` asks structured questions across four phases:

**Phase 1 — Environment**
Tenancy OCID, compartment OCID, OCI SDK installed and config validated, OCI Vault with encryption key available.

**Phase 2 — Network**
Which VCN and private subnet? Is there a DBM Private Endpoint in this VCN? Does the security list have ingress TCP **1522** from the subnet CIDR?

> **Gotcha surfaced here:** ADB Shared uses port **1522** for TCPS, not 1521. Almost everyone gets this wrong the first time. Missing this rule produces a generic JDBC timeout with no hint that the port is the cause.

**Phase 3 — ADB Specification** *(skipped if ADB already exists)*
DB name, workload type (OLTP/DW), **ECPU not OCPU** (the skill flags this explicitly — OCPU is deprecated), storage in TB, TLS-only recommended (PE provides network isolation).

**Phase 4 — DBM Prerequisites**
Vault secret for ADMIN password. IAM policy — **two statements required**, not one:

```
Allow any-user to read secret-family in compartment 'X'
  where ALL {target.secret.id = '<ocid>',
             request.principal.type = 'dbmgmtmanageddatabase'}

Allow service dbmgmt to read secret-family in compartment 'X'
  where target.secret.id = '<ocid>'
```

> **Gotcha:** Statement 1 covers ongoing DBM access after the database is registered. Statement 2 covers the DBM service during the enablement call itself — when no managed database principal exists yet. Missing Statement 2 causes a silent `Not authorized to access the password secret` failure.

After the grill, a validation summary table is produced. Only when every row passes does the orchestration begin.

---

### Step 3a — `oci-dbm-network`

Validates the DBM Private Endpoint is ACTIVE and the security list has the TCP 1522 ingress rule. Adds the rule programmatically if missing.

The PE itself cannot be created via SDK in the current API version — the skill flags this and instructs the user to create it via OCI Console before proceeding.

---

### Step 3b — `oci-dbm-vault`

Creates the vault secret for the ADMIN password (Base64-encoded), then verifies both IAM policy statements are present. Adds missing statements to existing policies without overwriting what's already there.

> **Gotcha:** `UpdatePolicyDetails` must not include `version_date` — passing it (even as `None`) triggers a 400 from the IAM API.

---

### Step 3c — `oci-dbm-provision`

Creates the ADB if it doesn't exist. Key parameters:
- `compute_model='ECPU'` — required; OCPU deprecated
- `is_mtls_connection_required=False` — TLS-only with PE
- `admin_password` passed directly — **not** via vault fields (those are for customer-managed encryption keys, a different feature)
- `backup_retention_period_in_days=1` — minimum; API rejects 0

Polls every 2.5 minutes until `lifecycle_state == 'AVAILABLE'`. Captures `connection_strings.medium` — the full qualified service name needed for DBM enablement.

---

### Step 3d — `oci-dbm-enable`

The most technically nuanced step. There are **two** DBM enable APIs:

| API | What it does | What it misses |
|-----|-------------|----------------|
| `DatabaseClient.enable_autonomous_database_management()` | Sets `database_management_status=ENABLED` | Does NOT establish PE/credential connectivity |
| `DbManagementClient.enable_autonomous_database_management_feature()` | Full enablement with TCPS, PE, vault credentials | This is the correct one |

The old API produces a **false positive** — the OCI Console shows ENABLED, the SDK reports ADVANCED, but Jobs fail and SQL Monitoring doesn't work. `oci-dbm-enable` detects this state and clears it before re-enabling correctly.

**Proof of real connectivity:** After correct enablement, `get_managed_database().additional_details['databasePorts']` equals `'[ 1522 ]'`. This field is empty after the legacy API. It is the canary.

The correct SDK call structure (this took some discovery — the model hierarchy is not obvious from docs):

```python
from oci.database_management.models import (
    EnableAutonomousDatabaseManagementFeatureDetails,
    AutonomousDatabaseDiagnosticsAndManagementFeatureDetails,
    DatabaseConnectionDetails,
    PrivateEndPointConnectorDetails,
    BasicDatabaseConnectionStringDetails,
    DatabaseConnectionCredentialsByDetails,
)

feature_details = AutonomousDatabaseDiagnosticsAndManagementFeatureDetails(
    connector_details=PrivateEndPointConnectorDetails(
        connector_type='PE',
        private_end_point_id=dbm_pe_ocid
    ),
    database_connection_details=DatabaseConnectionDetails(
        connection_string=BasicDatabaseConnectionStringDetails(
            connection_type='BASIC',
            service=full_service_name,  # full qualified name from connection_strings.medium
            port=1522,
            protocol='TCPS'
        ),
        connection_credentials=DatabaseConnectionCredentialsByDetails(
            credential_type='DETAILS',
            user_name='ADMIN',
            password_secret_id=secret_ocid,
            role='NORMAL'
        )
    )
)

dbm_client.enable_autonomous_database_management_feature(
    autonomous_database_id=adb_ocid,
    enable_autonomous_database_management_feature_details=
        EnableAutonomousDatabaseManagementFeatureDetails(feature_details=feature_details)
)
```

---

## The End State

A user with no DBM experience and one OCI config file can:

1. Say *"How do I get started?"* → `oci-setup` validates their environment
2. Say *"Start the database management server"* → MCP server wires in 24 tools
3. Say *"I want to create a new ADB and enable DBM"* → `oci-dbm-commission` walks them through it, step by step, with confirmation at each stage
4. Receive a commissioning report confirming `management_option=ADVANCED` and `databasePorts=[ 1522 ]`

No OCI Console navigation. No manual policy editing. No debugging port timeouts.

---

## What We Learned Building This

### The two DBM enable APIs
`DatabaseClient.enable_autonomous_database_management()` is monitoring-only. `DbManagementClient.enable_autonomous_database_management_feature()` with `DIAGNOSTICS_AND_MANAGEMENT` is what you need. Check `databasePorts` on the managed database object — not the ADB object — for confirmation.

### IAM needs two statements, not one
The enablement call runs as the DBM service principal, not as a managed database principal. Missing the second statement produces a silent auth failure that looks like a connectivity problem.

### Port 1522 not 1521
Every ADB Shared instance uses TCPS on 1522. The error you get when this is missing gives no hint of the cause.

### `UpdatePolicyDetails` — omit `version_date`
Even passing `None` triggers a 400. Just omit the field entirely.

### `backup_retention_period_in_days` minimum is 1
The API rejects 0. If you want minimal storage footprint, 1 is the floor.

### The SDK model hierarchy for the feature API is not flat
`EnableAutonomousDatabaseManagementFeatureDetails` takes a single `feature_details` field, not the connection/credential fields directly. The subclass `AutonomousDatabaseDiagnosticsAndManagementFeatureDetails` sets the feature type automatically.

---

## What's Next

**v1.1 — Operational skills:**
- `oci-dbm-diagnose` — natural language DB diagnostics (AWR, wait events, load)
- `oci-dbm-performance` — fleet-wide health overview
- `oci-dbm-jobs` — create and monitor DB Management jobs
- `oci-dbm-sql-tuning` — SQL Tuning Advisor workflow with index recommendations

**OPSI integration** — Oracle Performance Insights for ADDM recommendations and SQL insights beyond what DBM alone provides.

---

## Try It

GitHub: [sriramvrinda-oss/oci-db-management-mcp-server](https://github.com/sriramvrinda-oss/oci-db-management-mcp-server)

The skills shown here are Claude Code skills — they run inside Claude's agentic framework and invoke the MCP server tools. The MCP server itself is a standard Python package that can be used with any MCP-compatible client.

---

*Built with: OCI Python SDK 2.173.0 · Claude Sonnet 4.6 · Model Context Protocol*

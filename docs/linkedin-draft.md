# LinkedIn Article

---

## From "I have an Oracle ADB" to AI-Driven Database Management in One Conversation

One sentence to kick it off:

> *"I have an Oracle Autonomous Database on OCI and I want Claude to manage and monitor it. How do I get started?"*

That single prompt now triggers a complete onboarding flow — credential validation, network setup, vault configuration, ADB provisioning, and full Database Management enablement. Guided. Confirmed at each step. No scripts to write.

---

### What's under the hood

An MCP (Model Context Protocol) server wrapping the OCI Database Management SDK, paired with a chain of Claude skills that know the right questions to ask, the gotchas to surface, and the APIs to call.

```
You (natural language)
  → Claude
    → MCP Server (24 OCI DBM tools)
      → OCI Database Management APIs
        → Your Autonomous Database
```

The skill chain:

```
oci-setup → oci-dbm-server → oci-dbm-commission
                                  ├─ oci-dbm-network    (PE + port 1522)
                                  ├─ oci-dbm-vault      (secret + IAM)
                                  ├─ oci-dbm-provision  (ADB)
                                  └─ oci-dbm-enable     (full management)
```

---

### A few things we learned the hard way

**There are two DBM enable APIs. Only one of them actually works.**

The first (`DatabaseClient.enable_autonomous_database_management`) reports ENABLED. The OCI Console shows green. Jobs fail. SQL Monitoring doesn't work. It's a false positive — it enables monitoring flags only, not real TCPS connectivity.

The second (`DbManagementClient.enable_autonomous_database_management_feature` with `DIAGNOSTICS_AND_MANAGEMENT`) establishes actual connectivity via Private Endpoint and vault credentials. The tell: check `additional_details['databasePorts']` on the managed database object. Real enablement shows `[ 1522 ]`. Monitoring-only shows nothing.

**ADB uses port 1522, not 1521.**

Missing that ingress rule on your security list gives you a generic JDBC timeout. No hint that the port is the cause.

**The IAM policy needs two statements.**

Statement 1 covers ongoing DBM access via the managed database principal. Statement 2 covers the DBM service during the enablement call itself — before any managed database principal exists. Missing the second one produces a silent auth failure that looks like a connectivity problem.

**`UpdatePolicyDetails` must not include `version_date`.**

Even passing it as `None` triggers a 400 from the IAM API. Just omit it.

These aren't documentation gaps anymore — they're baked into the skill chain so the next person doesn't hit them.

---

### What the commissioning report looks like

```
AIDB — Commissioning Complete

ADB state:              AVAILABLE
management_option:      ADVANCED
databasePorts:          [ 1522 ]
connectionProtocol:     TCPS
connectorType:          PE
Service:                ep8c8t82piuc9mv_aidb_medium.adb.oraclecloud.com
```

That's the proof. `databasePorts=[ 1522 ]` means Jobs, SQL Monitoring, and Performance Hub all work.

---

### What's coming in v1.1

Once the onboarding is solid, the operational skills follow:

- `oci-dbm-diagnose` — "What is my database waiting on right now?"
- `oci-dbm-performance` — fleet health overview across all managed databases
- `oci-dbm-jobs` — run SQL via DB Management, monitor execution
- `oci-dbm-sql-tuning` — SQL Tuning Advisor workflow with index recommendations

And OPSI integration for ADDM insights beyond what DBM alone provides.

---

### Try it

The MCP server and onboarding skills are open source on GitHub:
**[sriramvrinda-oss/oci-db-management-mcp-server](https://github.com/sriramvrinda-oss/oci-db-management-mcp-server)**

MIT licensed. The skills run inside Claude Code. The MCP server works with any MCP-compatible client.

---

*#OCI #Oracle #DatabaseManagement #MCP #Claude #AI #AutonomousDatabase #CloudEngineering*

---

## Short post version (to share the article)

Just published: how we turned this one prompt —

> *"I have an Oracle ADB and I want Claude to manage it. How do I get started?"*

— into a complete ADB provisioning and DBM enablement workflow, guided by Claude.

The hard part wasn't the code. It was finding the two-API trap, the silent IAM failure, the port nobody documents, and the false-positive Console state that makes you think you're done when you're not.

All of it is now baked into an open-source MCP server + skill chain.

Full write-up in the article. GitHub link in comments.

*#Oracle #OCI #MCP #Claude #AutonomousDatabase*

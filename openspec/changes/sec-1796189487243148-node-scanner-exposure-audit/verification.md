---
task_id: SEC-1796189487243148
change: sec-1796189487243148-node-scanner-exposure-audit
commit_sha: null
local: required
local_evidence: null
remote_ci: required
remote_ci_evidence: null
dry_run: not_applicable
dry_run_evidence: The check changes no node.
staging: required
staging_evidence: null
live: not_applicable
live_evidence: Runs against production nodes are separate operator-authorized actions.
client: not_applicable
client_evidence: No client change.
artifact: not_applicable
artifact_evidence: No release artifact is produced.
---

# Verification

Planning only; implementation evidence remains required.

## Requirement evidence

| Requirement | Execution step | Evidence | Result |
|---|---|---|---|
| REQ-NSA-SCOPE | SEC-1796189608588282 | Unit test that the target refuses without one exact host and makes no third-party request | required |
| REQ-NSA-CONTRACT | SEC-1796189569555957 | Unit test of an unexpected port against a stub listener contract | required |
| REQ-NSA-SIGNALS | SEC-1796189569555957 | Unit tests for each finding class, including the non-failing borrowed target | required |
| REQ-NSA-REPORT | SEC-1796189648138063 | Unit test of report mode and name, and the staging run record | required |

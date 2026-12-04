---
task_id: SCR-1796397953358001
change: scr-1796397953358001-technical-names-for-apparatus-identifiers
commit_sha: null
local: required
local_evidence: null
remote_ci: required
remote_ci_evidence: null
dry_run: not_applicable
dry_run_evidence: No deploy controller or rendered deployment input changes.
staging: not_applicable
staging_evidence: Operator-box tools only; no node or staging resource changes.
live: not_applicable
live_evidence: Reinstalling operator crons is an operator step outside source closure.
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
| REQ-NAMES-TECHNICAL | SCR-1796398004745635 | `git grep` finds the old identifiers only at the upstream package pin and CLI; cron install test shows the renamed target | required |
| REQ-NAMES-CHECK-CASE | SCR-1796398019001350 | Parametrized docs label test fails on a lower-case apparatus word in a table cell | required |

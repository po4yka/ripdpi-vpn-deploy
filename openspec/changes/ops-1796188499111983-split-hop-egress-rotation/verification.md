---
task_id: OPS-1796188499111983
change: ops-1796188499111983-split-hop-egress-rotation
commit_sha: null
local: required
local_evidence: null
remote_ci: required
remote_ci_evidence: null
dry_run: required
dry_run_evidence: null
staging: required
staging_evidence: null
live: not_applicable
live_evidence: Each production replacement is a separate operator-authorized action.
client: required
client_evidence: null
artifact: not_applicable
artifact_evidence: No release artifact is produced.
---

# Verification

Planning only; implementation evidence remains required.

## Requirement evidence

| Requirement | Execution step | Evidence | Result |
|---|---|---|---|
| REQ-SHR-DETECT | OPS-1796188611529655 | promtool cases for an egress block and a reachable egress on a pair | required |
| REQ-SHR-REPLACE | OPS-1796188721583153 | Runbook, provider root tests if changed, and the staging replacement record | required |
| REQ-SHR-FAILCLOSED | OPS-1796188793946433 | Staging record that Node A sourced no recipient flow while the tunnel was down | required |

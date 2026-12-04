---
task_id: ANS-1796397696058626
change: ans-1796397696058626-refuse-subscription-bootstrap-dir
commit_sha: null
local: required
local_evidence: null
remote_ci: required
remote_ci_evidence: null
dry_run: not_applicable
dry_run_evidence: Role-entry refusal is covered by unit tests and Molecule; no deploy controller change.
staging: not_applicable
staging_evidence: No runtime behaviour changes for inventories without the key.
live: not_applicable
live_evidence: Source-only change; the next authorized deploy applies it.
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
| REQ-SUB-BOOTSTRAP-DIR-RETIRED | ANS-1796397738172150 | Unit test of the role-entry refusal with the key set; Molecule converge and idempotence without it | required |

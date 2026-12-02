---
task_id: OPS-1796187101182362
change: ops-1796187101182362-split-hop-production-promotion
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
live_evidence: Enabling a production pair is a separate operator decision per cohort.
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
| REQ-SHP-GATE | OPS-1796188024565237 | Staging evidence of the blocking tasks and a 72-hour soak record or waiver | required |
| REQ-SHP-PAIR | OPS-1796188140340874 | Unit test of the `site.yml` refusal for a half pair and a passing complete pair | required |
| REQ-SHP-DOCS | OPS-1796188232284582 | `make docs-check` and the updated decision and runbook pages | required |

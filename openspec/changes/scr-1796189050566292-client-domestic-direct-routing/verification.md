---
task_id: SCR-1796189050566292
change: scr-1796189050566292-client-domestic-direct-routing
commit_sha: null
local: required
local_evidence: null
remote_ci: required
remote_ci_evidence: null
dry_run: not_applicable
dry_run_evidence: No deploy controller or node runtime change.
staging: required
staging_evidence: null
live: not_applicable
live_evidence: Production devices receive the rule on their next subscription refresh, a separate operator decision.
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
| REQ-DDR-ROUTE | SCR-1796189183771265 | Unit test of rule order and the direct DNS server in a rendered payload | required |
| REQ-DDR-PIN | SCR-1796189183771265 | Unit test that an unpinned dataset reference refuses before output | required |
| REQ-DDR-OPTOUT | SCR-1796189343408378 | Unit test of the opt-out payload and staging records for both devices | required |
| REQ-DDR-DOCS | SCR-1796189262302269 | `make docs-check` and the qualified ID of the RIPDPI consumer task | required |

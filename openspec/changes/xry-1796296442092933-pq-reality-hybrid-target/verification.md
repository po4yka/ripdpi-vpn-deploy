---
task_id: XRY-1796296442092933
change: xry-1796296442092933-pq-reality-hybrid-target
commit_sha: null
local: required
local_evidence: null
remote_ci: required
remote_ci_evidence: null
dry_run: not_applicable
dry_run_evidence: The validator does not deploy and changes no deploy controller input.
staging: not_applicable
staging_evidence: Native tests run controlled hybrid and classical TLS servers; no node changes.
live: required
live_evidence: null
client: not_applicable
client_evidence: Supported client fingerprints already offer the hybrid group; no client material changes.
artifact: not_applicable
artifact_evidence: No release artifact is produced.
---

# Verification

Planning only; implementation evidence remains required.

## Requirement evidence

| Requirement | Execution step | Evidence | Result |
|---|---|---|---|
| REQ-PROTO-RTV-PQ-GROUP | XRY-1796296502698106 | Native test: controlled servers report hybrid, classical and unavailable | required |
| REQ-PROTO-RTV-PQ-ADMIT | XRY-1796296527090248 | Test: classical borrowed candidate fails with classical_group; accepted target unchanged | required |
| REQ-PROTO-RTV-PQ-MONITOR | XRY-1796296551165946 | Test: two classical runs notify; no secret or deploy call | required |
| REQ-PROTO-RTV-PQ-ADMIT | XRY-1796296577493101 | Categorical report of the accepted target from a filtered vantage | required |

---
task_id: ANS-1796296225974174
change: ans-1796296225974174-pq-wireguard-required-psk
commit_sha: null
local: required
local_evidence: null
remote_ci: required
remote_ci_evidence: null
dry_run: required
dry_run_evidence: null
staging: required
staging_evidence: null
live: required
live_evidence: null
client: not_applicable
client_evidence: The tunnels are node to node; no client material changes.
artifact: not_applicable
artifact_evidence: No release artifact is produced.
---

# Verification

Planning only; implementation evidence remains required.

## Requirement evidence

| Requirement | Execution step | Evidence | Result |
|---|---|---|---|
| REQ-PQ-PSK-REQUIRED | ANS-1796296282519993 | Schema tests: missing, empty and malformed keys fail | required |
| REQ-PQ-PSK-RENDERED | ANS-1796296304211058 | Snapshot goldens and Molecule converge show PresharedKey in all four configurations | required |
| REQ-PQ-PSK-MATCH | ANS-1796296329425389 | Test: different split-hop keys fail | required |
| REQ-PQ-PSK-RENDERED | ANS-1796296352742710 | Staging pair: handshake and data path pass with the key | required |

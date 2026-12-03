---
task_id: ANS-1796295992948470
change: ans-1796295992948470-pq-nginx-hybrid-group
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
| REQ-PQ-NGINX-HYBRID-FIRST | ANS-1796296055359486 | Snapshot goldens: hybrid-first list for OpenSSL 3.5 | required |
| REQ-PQ-NGINX-HYBRID-FIRST | ANS-1796296107268291 | Molecule on Debian 13: hybrid client gets X25519MLKEM768, classical client gets X25519 | required |
| REQ-PQ-NGINX-HYBRID-FIRST | ANS-1796296137294373 | Staging capture on a Debian 13 node for both client kinds | required |
| REQ-PQ-NGINX-CLASSICAL-FALLBACK | ANS-1796296055359486 | Snapshot goldens: classical list for OpenSSL 3.0 | required |
| REQ-PQ-NGINX-CLASSICAL-FALLBACK | ANS-1796296107268291 | Molecule on Ubuntu 24.04: `nginx -t` passes | required |
| REQ-PQ-NGINX-DEBIAN-TLS | ANS-1796296082307441 | Gate test on Debian 13 facts; Molecule installs the pinned Certbot; certificate key type is ECDSA P-256 | required |

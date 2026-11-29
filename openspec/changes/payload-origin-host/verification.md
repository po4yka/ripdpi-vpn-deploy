---
task_id: ANS-1795975692822275
change: payload-origin-host
commit_sha: null
local: required
local_evidence: null
remote_ci: required
remote_ci_evidence: null
dry_run: required
dry_run_evidence: null
staging: not_applicable
staging_evidence: "The origin is not a VPN node and has no staging environment; its Molecule scenario covers request handling and the live acceptance covers TLS and reachability."
live: required
live_evidence: null
client: not_applicable
client_evidence: "No client consumes the origin directly; liveness sentinels and the operator probe are the consumers and are covered by the live gate."
artifact: not_applicable
artifact_evidence: "The change ships no build artifact."
---

# Verification

## Requirement evidence

| Requirement | Execution step | Evidence | Result |
|---|---|---|---|
| REQ-PAYLOAD-ORIGIN-ONLY-PROBE | ANS-1795976435714177 | Molecule verify: POST round trip, 400, 403, 404 cases | pending |
| REQ-PAYLOAD-ORIGIN-UNTRANSFORMED | ANS-1795976435714177 | Molecule verify: `Accept-Encoding: gzip` case | pending |
| REQ-PAYLOAD-ORIGIN-BOUNDED | ANS-1795976435714177 | Molecule verify: 413 case, loopback-only listener, DynamicUser unit | pending |
| REQ-PAYLOAD-ORIGIN-TLS | ANS-1795977667756400 | `make probe-payload-throttle HOST=<name> UPLOAD=1` | pending |
| REQ-PAYLOAD-ORIGIN-SURFACE | ANS-1795976909105040 | `tests/unit/test_payload_origin.py`, bootstrap pairing tests, live dry run | pending |
| REQ-PAYLOAD-ORIGIN-NO-SECRETS | ANS-1795977292066579 | Runbook recovery section; playbook loads no SOPS document | pending |

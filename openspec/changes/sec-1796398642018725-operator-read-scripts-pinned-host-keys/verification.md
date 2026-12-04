---
task_id: SEC-1796398642018725
change: sec-1796398642018725-operator-read-scripts-pinned-host-keys
commit_sha: null
local: required
local_evidence: null
remote_ci: required
remote_ci_evidence: null
dry_run: not_applicable
dry_run_evidence: No deploy controller or rendered deployment input changes.
staging: not_applicable
staging_evidence: The stub-ssh test exercises the option set and the refusal; strict checking against a pin is the path issue-bootstrap.sh already uses on real nodes.
live: not_applicable
live_evidence: Source-only operator script change; the next authorized operator read uses it.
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
| REQ-SEC-READ-PINNED-HOST-KEY | SEC-1796398710672385 | Stub-ssh test asserts the strict options and pin path for each script and the refusal on exit 255 | required |

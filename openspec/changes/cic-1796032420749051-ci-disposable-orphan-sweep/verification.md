---
task_id: CIC-1796032420749051
change: cic-1796032420749051-ci-disposable-orphan-sweep
commit_sha: null
local: passed
local_evidence: "pytest tests/unit/test_ci_orphan_sweep.py tests/unit/test_credentialed_deploy_gate_contract.py: 42 passed; make actionlint-check, make zizmor-check, make docs-check: exit 0"
remote_ci: required
remote_ci_evidence: null
dry_run: required
dry_run_evidence: null
staging: not_applicable
staging_evidence: The sweep has no staging node; its first protected dry-run dispatch is the dry-run gate.
live: required
live_evidence: null
client: not_applicable
client_evidence: No client configuration or bundle changes.
artifact: not_applicable
artifact_evidence: The workflow uploads no artifact; its JSON report is in the job log.
---

# Verification

## Requirement evidence

| Requirement | Execution step | Evidence | Result |
|---|---|---|---|
| REQ-ORPHAN-SWEEP-SCOPE | CIC-1796032840667002 | `python3 -m pytest tests/unit/test_ci_orphan_sweep.py` (fresh kept, old selected, operator staging and production ignored, later page read) | passed (local) |
| REQ-ORPHAN-SWEEP-FAIL-CLOSED | CIC-1796032840667002 | same file: listing failure, malformed listing, partial identity, foreign disk and creation-time cases send no stop or delete | passed (local) |
| REQ-ORPHAN-SWEEP-REMOVAL | CIC-1796032840667002 | same file: stop, delete with disks, 404 confirmation; refused delete fails `main` with a report and no UUID | passed (local) |
| REQ-ORPHAN-SWEEP-GATE | CIC-1796033010614869 | `tests/unit/test_credentialed_deploy_gate_contract.py`, `make actionlint-check`, `make zizmor-check` | passed (local) |
| REQ-ORPHAN-SWEEP-OPT-IN | CIC-1796044921925859 | `tests/unit/test_ci_orphan_sweep.py::test_only_the_owner_switch_lets_the_workflow_delete` runs the workflow step with a stub `python3`; `::test_list_mode_warns_when_something_would_be_removed` | passed (local) |

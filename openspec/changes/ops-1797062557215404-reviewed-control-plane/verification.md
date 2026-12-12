---
task_id: OPS-1797062557215404
change: ops-1797062557215404-reviewed-control-plane
commit_sha: null
local: required
local_evidence: "The first make -k check identified installer, runbook and age fixture failures and a collection download error. The failed cases, make validate and the offline package check passed on rerun. The final aggregate result is pending."
remote_ci: required
remote_ci_evidence: null
dry_run: not_applicable
dry_run_evidence: This pull request does not select a deployed fleet.
staging: not_applicable
staging_evidence: No provider resources are requested.
live: not_applicable
live_evidence: No live operation is part of source verification.
client: not_applicable
client_evidence: No physical device is selected.
artifact: not_applicable
artifact_evidence: No release is requested.
---

# Verification

## Requirement evidence

| Requirement | Execution step | Evidence | Result |
|---|---|---|---|
| REQ-CTRL-REVIEW | OPS-1797062671194601 | `test_apply_requires_the_exact_policy_review` and `test_reviewed_runtime_rejects_changed_inputs_before_remote_use` | Passed |
| REQ-CTRL-DEVICE | OPS-1797062671194601 | `test_verification_is_independent_of_completion_and_cannot_consume_a_new_id` and `test_replace_credentials_or_rotate_grants` | Passed |
| REQ-CTRL-DELIVERY | OPS-1797062671194601 | `test_interrupted_regeneration_keeps_one_complete_prior_bundle`, `test_recipient_route_must_serve_exact_payload_before_release` and `test_restore_workflow_contract.py` | Passed |
| REQ-CTRL-INTERFACE | OPS-1797062671194601 | `test_control_plane.py` and installed command dispatch in `make vpnd-package-check` | Passed |

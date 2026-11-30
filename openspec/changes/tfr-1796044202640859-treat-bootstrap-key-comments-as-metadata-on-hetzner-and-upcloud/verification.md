---
task_id: TFR-1796044202640859
change: tfr-1796044202640859-treat-bootstrap-key-comments-as-metadata-on-hetzner-and-upcloud
commit_sha: null
local: passed
local_evidence: "Uncommitted tree on 19407d30: tofu test hetzner 70 passed and upcloud 107 passed (the new lifecycle runs failed before the code change: hetzner 1, upcloud 3); python3 -m pytest -q tests/unit/test_provider_bootstrap_lifecycle.py -m native_runtime --fail-on-skip 25 passed; tofu fmt -check and tofu validate exit 0 for both roots"
remote_ci: required
remote_ci_evidence: null
dry_run: not_applicable
dry_run_evidence: No Ansible input changes.
staging: not_applicable
staging_evidence: No live action in this change; Terraform behavior is proven with mock apply-then-plan runs and the native lifecycle harness.
live: not_applicable
live_evidence: The next ordinary reviewed plan of each Hetzner and UpCloud environment is expected to show no change; this change runs no plan against real state.
client: not_applicable
client_evidence: No client-visible change.
artifact: not_applicable
artifact_evidence: No release artifact.
---

# Verification

## Requirement evidence

| Requirement | Execution step | Evidence | Result |
|---|---|---|---|
| REQ-CIID-SEPARATE | TFR-1796045813871598 | `terraform/providers/hetzner/tests/lifecycle.tftest.hcl` runs `edited_comment_keeps_identity` (registered key text kept) and `changed_key_body_is_refused` (key postcondition); native `test_public_key_newline_respects_provider_identity_contract` and `test_unchanged_identity_has_no_resource_changes` assert no-op plans for Hetzner | passed |
| REQ-CIID-SEPARATE | TFR-1796047115809839 | `terraform/providers/upcloud/tests/lifecycle.tftest.hcl` runs `edited_comment_keeps_identity` (stored login kept), `changed_key_body_is_refused` and `changed_admin_user_is_refused` (server postcondition) | passed |
| REQ-CIID-SEPARATE | TFR-1796047600403944 | native `test_identity_edits_are_blocked_by_exact_server_lifecycle`: Hetzner key-body edit fails at the key postcondition; username and SSH port edits still fail at `prevent_destroy` on all three roots | passed |

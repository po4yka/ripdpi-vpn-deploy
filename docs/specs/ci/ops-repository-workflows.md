# ci/ops-repository-workflows Specification

Covers: `templates/ops-repo/.github/workflows/*`, `scripts/ops_execution.py`, `scripts/ops_secrets_prepare.py`, `scripts/ops-receipts-remote.sh`

## Purpose
Run fleet operations from merged request files in the private ops repository: each mutation runs once after the operator merges it, device credentials are prepared offline in CI, the fleet is checked every day, and every run leaves a receipt that a reader without Actions access can use. The operator procedure is in [the ops workflows how-to](../../how-to/ops-workflows.md).

## Requirements

### Requirement: REQ-OPSWF-EXECUTE-ONCE — Merged requests run once after the operator merges

The `merge-execute` workflow MUST claim each pending request on `ops-receipts` before it acts. A merged `none`, `plan` or `dry-run` request MUST stay read-only. A mutation MUST act only on the operation, targets and inputs that its merged pull-request preview dry-ran or planned. An apply or destroy MUST use the encrypted saved plan of its kind. A recorded success MUST make a rerun skip. A rerun after an interrupted or failed mutation MUST stop for operator review and MUST NOT repeat the mutation; only a later success of the same mutation reconciles the earlier failures.

#### Scenario: Rerun after success

- **WHEN** the workflow runs again for a request that has a success receipt
- **THEN** the job does not act and records the skip
- Test: tests/unit/test_ops_execution.py::test_success_is_recorded_once_and_a_rerun_skips

#### Scenario: Interrupted mutation

- **WHEN** a mutation stopped after its claim and before its receipt
- **THEN** a rerun halts the mutation and a read-only request is claimed again
- Test: tests/unit/test_ops_execution.py::test_interrupted_mutation_halts_but_read_only_request_reclaims

#### Scenario: Inputs differ from the preview

- **WHEN** a merged mutation names inputs that its preview did not dry-run
- **THEN** the mutation does not act
- Test: tests/unit/test_ops_execution.py::test_mutation_acts_only_on_the_inputs_its_preview_dry_ran

### Requirement: REQ-OPSWF-SECRETS-IN-CI — Device credentials are prepared offline in CI and activated by a separate deploy

The `ops-secrets` job MUST prepare a merged `issue-device` or `revoke-device` request in memory with the CI age key, change only `config/<env>.secrets.sops.yaml` of the request targets, and make no host connection. Its output MUST contain no secret value, URL, QR code or client delivery material. The job MUST commit the changed secrets documents and one prepared `none` request, and nothing else, to `ops-secrets/<request-id>`, and open a pull request for operator review. The prepared pull request MUST NOT deploy. Only a separate `deploy` request, previewed and merged after that pull request, activates the change on a node.

`rotate-credentials` MUST be refused with `rotation-needs-encrypted-delivery`: a rotation cuts off every device on the node, and CI has no encrypted client delivery. Issuance MUST refuse a device name that exists anywhere in the fleet, revocation MUST refuse an absent device and MUST target every host of the device, and both MUST refuse while a device operation is unfinished. A refusal before the first write MUST leave every file unchanged.

#### Scenario: Issue a device

- **WHEN** a merged `issue-device` request is prepared
- **THEN** the targets share one new identity, only their secrets documents change, and the prepared tree passes the ops pull request rule
- Test: tests/unit/test_ops_secrets_prepare.py::test_issue_shares_one_identity_and_keeps_ciphertext
- Test: tests/unit/test_ops_secrets_prepare.py::test_prepared_tree_passes_the_ops_pull_request_rule

#### Scenario: Revoke a device

- **WHEN** a merged `revoke-device` request is prepared
- **THEN** the device is removed from every target and its token hashes are added to `subscription.revoked_tokens`
- Test: tests/unit/test_ops_secrets_prepare.py::test_revoke_removes_the_device_and_records_the_token_hash

#### Scenario: Rotation

- **WHEN** a `rotate-credentials` request is prepared
- **THEN** preparation fails with `rotation-needs-encrypted-delivery` and no file changes
- Test: tests/unit/test_ops_secrets_prepare.py::test_rotation_is_refused_with_its_category

### Requirement: REQ-OPSWF-SCHEDULED — Drift and verify run every day

The `scheduled` workflow MUST run every day without a request. It MUST run a drift `tofu plan` for every root that has tfvars in the ops repository, and verify with the acceptance checks for every host that has deploy inputs. A non-empty drift plan or a failed verify MUST fail its job, so that GitHub notifies the operator. The run MUST record one receipt that names each check, its target and its outcome, and the receipt MUST fail when any check failed.

#### Scenario: Drift found

- **WHEN** a provider resource changed outside OpenTofu
- **THEN** the drift job of that root fails and the receipt names the root
- Test: tests/unit/test_ops_ci_tofu.py::test_drift_fails_on_any_change_and_names_the_root
- Test: tests/unit/test_ops_execution.py::test_scheduled_run_records_every_check_and_fails_on_any_failure

### Requirement: REQ-OPSWF-RECEIPTS — Every run leaves a readable receipt

Each run MUST record its request ID, operation, targets, public repository revision, run URL and outcome on the `ops-receipts` branch. Only the executor deploy key MAY write that branch. A receipt MUST NOT contain a secret value or a token-bearing or foreign run URL. A request ID reused with other content MUST be refused, and a concurrent writer MUST NOT replace the first record.

#### Scenario: Concurrent writers

- **WHEN** two runs record the same request at the same time
- **THEN** the first record stays
- Test: tests/unit/test_ops_execution.py::test_concurrent_writer_keeps_the_first_record
- Test: tests/unit/test_ops_execution.py::test_receipt_refuses_token_bearing_or_foreign_run_urls
- Test: tests/unit/test_ops_execution.py::test_request_id_reuse_with_other_content_is_refused

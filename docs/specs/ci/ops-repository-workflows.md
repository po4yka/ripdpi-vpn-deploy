# ci/ops-repository-workflows Specification

Covers: `templates/ops-repo/.github/workflows/*`, `scripts/ops_execution.py`, `scripts/ops_secrets_prepare.py`, `scripts/ops_client_delivery.py`, `scripts/ops_device_artifacts.py`, `scripts/ops_recipient.py`, `scripts/validate-ops-request.py`, `scripts/ops-receipts-remote.sh`

## Purpose
Run fleet operations from merged request files in the private ops repository: each mutation runs once after the operator merges it, device credentials are prepared offline in CI, the fleet is checked every day, and every run leaves a receipt that a reader without Actions access can use. The operator procedure is in [the ops workflows how-to](../../how-to/ops-workflows.md).

## Requirements

### Requirement: REQ-OPSWF-EXECUTE-ONCE — Merged requests run once after the operator merges

The `merge-execute` workflow MUST claim each pending request on `ops-receipts` before it acts. A merged `none`, `plan` or `dry-run` request MUST stay read-only. A mutation MUST act only on the operation, targets and inputs that its merged pull-request preview dry-ran or planned. An apply or destroy MUST use the encrypted saved plan of its kind. A recorded success MUST make a rerun skip. A rerun after an interrupted or failed mutation MUST stop for operator review and MUST NOT repeat the mutation; only a later success of the same mutation, with the same operation, targets and parameters, reconciles the earlier failures.

#### Scenario: Rerun after success

- **WHEN** the workflow runs again for a request that has a success receipt
- **THEN** the job does not act and records the skip
- Test: tests/unit/test_ops_execution.py::test_success_is_recorded_once_and_a_rerun_skips

#### Scenario: Interrupted mutation

- **WHEN** a mutation stopped after its claim and before its receipt
- **THEN** a rerun halts the mutation and a read-only request is claimed again
- Test: tests/unit/test_ops_execution.py::test_interrupted_mutation_halts_but_read_only_request_reclaims

#### Scenario: A success for another device

- **WHEN** a device request failed and a later request of the same operation and targets for another device succeeds
- **THEN** the failed request stays unreconciled until a request with its own parameters succeeds
- Test: tests/unit/test_ops_execution.py::test_a_success_for_another_device_does_not_reconcile_a_failure
- Test: tests/unit/test_ops_execution.py::test_a_later_success_of_the_same_mutation_reconciles_earlier_failures

#### Scenario: Inputs differ from the preview

- **WHEN** a merged mutation names inputs that its preview did not dry-run
- **THEN** the mutation does not act
- Test: tests/unit/test_ops_execution.py::test_mutation_acts_only_on_the_inputs_its_preview_dry_ran

### Requirement: REQ-OPSWF-SECRETS-IN-CI — Device credentials are prepared offline in CI and activated by a separate deploy

The `ops-secrets` job MUST prepare a merged `issue-device`, `revoke-device`, `set-recipient` or `rotate-credentials` request in memory with the CI age key, change only `config/<env>.secrets.sops.yaml` of the request targets, and make no host connection. Its output MUST contain no secret value, URL, QR code or client delivery material. The job MUST commit the changed secrets documents and one prepared `none` request, and nothing else, to `ops-secrets/<request-id>`, and open a pull request for operator review. The prepared pull request MUST NOT deploy. Only a separate `deploy` request, previewed and merged after that pull request, activates a credential change on a node; a recipient change touches no node and needs no deploy.

Issuance MUST store the request's recipient key as `client_registry.<device>.delivery_recipient` and MUST refuse a device name that exists anywhere in the fleet. Revocation MUST remove the recipient, MUST refuse an absent device and MUST target every host of the device. A rotation MUST replace the credentials of every active device on the targets, keep each recipient and cohort selection, and add the old token hashes to `subscription.revoked_tokens`. A rotation MUST be refused with `rotation-device-without-recipient` while any active device has no recipient, and with `rotate-targets-must-cover-device-hosts` when the targets differ from the hosts of a device. Setting a recipient MUST add `delivery_recipient` to an active device that has none, MUST change nothing else, and MUST be refused for an absent or inactive device, a device that already has a recipient, or targets that differ from the hosts of the device. All four MUST refuse while a device operation is unfinished. A refusal before the first write MUST leave every file unchanged.

#### Scenario: Issue a device

- **WHEN** a merged `issue-device` request is prepared
- **THEN** the targets share one new identity, only their secrets documents change, the recipient is stored in the registry, and the prepared tree passes the ops pull request rule
- Test: tests/unit/test_ops_secrets_prepare.py::test_issue_shares_one_identity_and_keeps_ciphertext
- Test: tests/unit/test_ops_secrets_prepare.py::test_prepared_tree_passes_the_ops_pull_request_rule
- Test: tests/unit/test_ops_client_delivery.py::test_revocation_drops_the_recipient

#### Scenario: Revoke a device

- **WHEN** a merged `revoke-device` request is prepared
- **THEN** the device is removed from every target and its token hashes are added to `subscription.revoked_tokens`
- Test: tests/unit/test_ops_secrets_prepare.py::test_revoke_removes_the_device_and_records_the_token_hash

#### Scenario: Rotate credentials

- **WHEN** a `rotate-credentials` request is prepared and every active device has a recipient
- **THEN** each device has new credentials in every target, keeps its recipient, and the old token hash is revoked
- Test: tests/unit/test_ops_client_delivery.py::test_rotation_replaces_credentials_and_delivers_them_to_the_stored_recipient

#### Scenario: Rotation without a recipient

- **WHEN** an active device on the targets has no recipient, or the targets do not cover its hosts
- **THEN** preparation fails with its category and no file changes
- Test: tests/unit/test_ops_client_delivery.py::test_rotation_is_refused_while_a_device_has_no_recipient
- Test: tests/unit/test_ops_client_delivery.py::test_rotation_must_cover_every_device_host

#### Scenario: Add a recipient to an earlier device

- **WHEN** a merged `set-recipient` request names an active device without a recipient and targets exactly its hosts
- **THEN** only `delivery_recipient` of that device changes, and a later rotation of the targets is no longer refused
- Test: tests/unit/test_ops_secrets_prepare.py::test_set_recipient_records_the_key_and_changes_no_credential
- Test: tests/unit/test_ops_secrets_prepare.py::test_set_recipient_lets_a_rotation_through

#### Scenario: Refused recipient change

- **WHEN** a `set-recipient` request names an absent or inactive device, a device that has a recipient, or targets that differ from its hosts
- **THEN** preparation fails with its category and no file changes
- Test: tests/unit/test_ops_secrets_prepare.py::test_set_recipient_refusals_leave_ciphertext_unchanged

### Requirement: REQ-OPSWF-ENCRYPTED-DELIVERY — Client configurations leave CI only as age ciphertext

A merged `deliver-device` request MUST make the `ops-delivery` job build the client configuration of each selected active device from the merged encrypted documents in memory and encrypt it to the `delivery_recipient` of the device before anything is written. The job MUST write only strict age-armored files for the selected transports, MUST run the ciphertext check before it uploads them, and MUST upload them only as an Actions artifact with a retention of at most 3 days. A file that is not age ciphertext MUST fail the job. The job MUST NOT print a configuration, URL or QR code, and MUST NOT write plaintext to the workspace, an artifact or a log. A device without a recipient or an inactive device MUST be refused, and the targets MUST cover every host of each selected device.

#### Scenario: Deliver to the recipient

- **WHEN** a `deliver-device` request names an issued device
- **THEN** the artifact directory holds one ciphertext file per artifact that only the identity of the recipient opens, and its content and log output show no credential
- Test: tests/unit/test_ops_client_delivery.py::test_issued_device_receives_only_ciphertext_that_its_key_opens

#### Scenario: Plaintext in the artifact directory

- **WHEN** a file is plain text, has a wrong name or a damaged armor, or the directory is empty
- **THEN** the check fails with `delivery-file-not-ciphertext` or `no-delivery-files`
- Test: tests/unit/test_ops_client_delivery.py::test_check_refuses_every_file_that_is_not_age_ciphertext

#### Scenario: Device that cannot receive

- **WHEN** the device has no recipient or is not active in the targets
- **THEN** the request fails and no file is written
- Test: tests/unit/test_ops_client_delivery.py::test_device_without_a_recipient_is_not_delivered
- Test: tests/unit/test_ops_client_delivery.py::test_unknown_device_is_not_delivered

#### Scenario: Encryption fails

- **WHEN** age refuses the recipient
- **THEN** the job fails with `encryption-failed` and keeps no output
- Test: tests/unit/test_ops_client_delivery.py::test_encryption_failure_is_refused_without_output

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

### Requirement: REQ-OPSWF-DELIVERY-PREFLIGHT — Confirm delivery before replacing credentials

The request validator MUST verify each classic or hybrid recipient with age for both `issue-device` and `set-recipient`. Before the first encrypted document changes, issuance and rotation MUST build and encrypt every affected artifact in memory using the delivery code. Preparation MUST discard the trial ciphertext. Delivery MUST use sing-box for REALITY and Hysteria2, native Xray for XHTTP, and a separate file per node for AmneziaWG or Naive. It MUST refuse a profile that lacks a usable route. It MUST NOT issue a RIPDPI bundle without address admission.

#### Scenario: An invalid recipient has the expected length

- **WHEN** the checksum of a classic or hybrid key is wrong
- **THEN** validation refuses the request without logging the recipient
- Test: tests/unit/test_validate_ops_request.py::test_wrong_checksum_refused_before_issuance

#### Scenario: A selected profile cannot be delivered

- **WHEN** a stored recipient, a renderer or encryption fails
- **THEN** the encrypted documents and prepared request set stay unchanged
- Test: tests/unit/test_ops_client_delivery.py::test_undeliverable_rotation_preserves_every_encrypted_authority

#### Scenario: Rotation includes native transports

- **WHEN** the device uses P1, P2 or a combined profile
- **THEN** the device can open each applicable file and recover the new credentials for every selected node
- Test: tests/unit/test_ops_client_delivery.py::test_issuance_and_rotation_deliver_each_enabled_transport

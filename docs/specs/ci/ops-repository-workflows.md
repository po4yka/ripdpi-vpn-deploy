# ci/ops-repository-workflows Specification

Covers: `templates/ops-repo/.github/workflows/*`, `scripts/ops_*.py`, `scripts/validate-ops-request.py`, `scripts/ops-ci-host.sh`, `scripts/ops-ci-tofu.sh`, `scripts/ops-receipts-remote.sh`

## Purpose
Run fleet operations from merged request files in the private ops repository: each mutation runs once after the operator merges it, device credentials are prepared offline in CI, the fleet is checked every day, and every run leaves a receipt that a reader without Actions access can use. The operator procedure is in [the ops workflows how-to](../../how-to/ops-workflows.md).

## Requirements

### Requirement: REQ-OPSWF-EXECUTE-ONCE — Merged requests run once after the operator merges

The `merge-execute` workflow MUST claim each pending request on `ops-receipts` before it acts. A merged `none`, `plan` or `dry-run` request MUST stay read-only. A mutation MUST act only on the operation, targets and inputs that its merged pull-request preview dry-ran or planned. An apply or destroy MUST use the encrypted saved plan of its kind. A recorded success MUST make a rerun skip. A rerun after an interrupted or failed mutation MUST stop for operator review and MUST NOT repeat the mutation. Only a later successful mutation that explicitly names an earlier claim in `reconciles` MAY supersede that claim. The operation, target set, all parameters and tree outside `requests/` MUST match the input digest of the earlier claim. A mismatch or missing digest MUST stop the new claim.

#### Scenario: Reconcile one failed operation

- **WHEN** two revocations on the same hosts name different devices, or the configuration changed between the claims
- **THEN** the second request cannot supersede the first and an explicit mismatched reference is refused
- Test: tests/unit/test_ops_execution.py::test_revoke_reconciliation_requires_explicit_reference_same_device_and_generation
- Test: tests/unit/test_ops_execution.py::test_a_later_success_of_the_same_mutation_reconciles_earlier_failures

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
- **THEN** the failed request stays unreconciled until a successful mutation explicitly references it in `reconciles` and matches its input digest
- Test: tests/unit/test_ops_execution.py::test_a_success_for_another_device_does_not_reconcile_a_failure
- Test: tests/unit/test_ops_execution.py::test_a_later_success_of_the_same_mutation_reconciles_earlier_failures

#### Scenario: Inputs differ from the preview

- **WHEN** a merged mutation names inputs that its preview did not dry-run
- **THEN** the mutation does not act
- Test: tests/unit/test_ops_execution.py::test_mutation_acts_only_on_the_inputs_its_preview_dry_ran

#### Scenario: Merge while the preview still runs

- **WHEN** a deploy or apply request merges before its pull-request preview has finished
- **THEN** the route waits for that preview within a budget that its job time limit covers, and refuses with `preview-still-running` only when the budget ends first
- Test: tests/unit/test_ops_execution.py::test_a_merge_during_its_preview_waits_for_that_preview
- Test: tests/unit/test_ops_execution.py::test_the_route_waits_for_merged_previews_within_its_job_budget

### Requirement: REQ-OPSWF-PLAN-SUMMARY — The plan summary names each changed resource

In a private repository, the summary of a plan, a destroy plan or a drift check MUST list each changed resource with its address, its actions and the names of the attributes that force a replacement. Deletions and replacements MUST come first. The summary MUST NOT contain attribute values. When the event does not prove that the repository is private, the summary MUST contain only the action counts.

#### Scenario: Replacement in a preview

- **WHEN** a plan replaces a server and updates a firewall
- **THEN** the replacement and the attribute that forces it come before the update, and no value is printed
- Test: tests/unit/test_ops_ci_tofu.py::test_plan_names_resources_only_in_a_private_repository

### Requirement: REQ-OPSWF-SECRETS-IN-CI — Device credentials are prepared offline in CI and activated by a separate deploy

The `ops-secrets` job MUST prepare a merged `issue-device`, `revoke-device`, `set-recipient` or `rotate-credentials` request in memory with the CI age key. It MUST edit only the `config/<env>.secrets.sops.yaml` documents of the request targets and make no host connection. Its output MUST contain no secret value, URL, QR code or client delivery material. The job MUST commit the changed secrets documents, one prepared `none` request and its single-line `config/device-generation` pointer, and nothing else, to `ops-secrets/<request-id>`, and open a pull request for operator review. The prepared pull request MUST NOT deploy. Only a separate `deploy` request, previewed and merged after that pull request, activates a credential change on a node. A recipient registration takes effect when the prepared pull request merges and MUST NOT require a deploy.

Issuance MUST store the request's recipient key as `client_registry.<device>.delivery_recipient` and MUST refuse a device name that exists anywhere in the fleet. Revocation MUST remove the recipient, MUST refuse an absent device and MUST target every host of the device. A rotation MUST replace the credentials of every active device on the targets, keep each recipient and cohort selection, and add the old token hashes to `subscription.revoked_tokens`. A rotation MUST be refused with `rotation-device-without-recipient` while any active device has no recipient, and with `rotate-targets-must-cover-device-hosts` when the targets differ from the hosts of a device. Setting a recipient MUST add only `delivery_recipient` to every registry copy of an active device that has none. Preparation MUST refuse an absent or inactive device, an existing recipient or a target set that differs from the full set of device hosts. All four MUST refuse while a device operation is unfinished. A refusal before the first write MUST leave every file unchanged.

Preparation and delivery MUST lock and read every VPN authority in `config/inventories/current.ini`. Missing, unreadable and busy authorities MUST stop the operation. The operation MUST NOT remove a lock that it did not create. A revocation MUST cover all actual credentials and all declared hosts. For delivery, rotation and recipient registration, all registry copies MUST agree on the ordered hosts and recipient status. A registered key MUST match in every copy. These operations MUST refuse an incomplete or contradictory set of authorities.

Preparation MUST validate all encrypted candidates before publication and recheck the source versions under lock. If publication fails, it MUST restore the previous batch or retain the encrypted recovery directory and block further device operations. The generation pointer MUST change with each prepared request, including the first one, so that independently prepared branches conflict even on disjoint targets.

The preparation job MUST compare the fetched main revision with the claimed revision before checkout. The tree outside `requests/` and the exact source request MUST match. The parent of an existing preparation branch MUST meet the same input checks before reuse.

Each `ops-secrets` receipt MUST identify the offline preparation stage with `stage: preparation`. Its `unverified` list MUST contain `merge`, `deployment`, `activation` and `revocation` in that order. A successful preparation MUST NOT confirm any of these outcomes.

#### Scenario: A receipt records only offline preparation

- **WHEN** the job records a success or failure for issuance, revocation, recipient registration or rotation
- **THEN** the stored receipt identifies the preparation stage and lists all four unverified outcomes. A delivery receipt omits both fields.
- Test: tests/unit/test_ops_execution.py::test_device_receipt_limits_preparation_to_the_offline_stage

#### Scenario: Main advances after a claim

- **WHEN** another request merges before preparation starts
- **THEN** unrelated requests alone may advance the checkout. A changed source request, fleet generation or public pin stops the job before checkout of the new revision and access to the CI age key.
- Test: tests/unit/test_ops_execution.py::test_preparation_checks_main_and_existing_branch_inputs_before_checkout

#### Scenario: Independent requests on different nodes

- **WHEN** an operator issues the same name on disjoint targets or revokes a device on a subset of its actual hosts
- **THEN** the second issuance and partial revocation fail, and concurrent preparations from the same revision cannot merge cleanly
- Test: tests/unit/test_ops_secrets_prepare.py::test_disjoint_issue_and_partial_revocation_cannot_hide_another_authority
- Test: tests/unit/test_ops_secrets_prepare.py::test_concurrent_prepared_branches_conflict_on_generation
- Test: tests/unit/test_ops_client_delivery.py::test_registry_hosts_must_agree_in_either_order

#### Scenario: Conflicting or interrupted device preparation

- **WHEN** an authority changes, a lock is busy, or publication stops before the last file
- **THEN** preparation preserves the concurrent change and foreign lock, restores the previous files on a recoverable error and refuses an interrupted transaction
- Test: tests/unit/test_ops_secrets_prepare.py::test_busy_foreign_lock_survives_and_prevents_writes
- Test: tests/unit/test_ops_secrets_prepare.py::test_concurrent_change_of_revoked_tokens_is_preserved
- Test: tests/unit/test_ops_secrets_prepare.py::test_batch_publication_failure_restores_all_authorities
- Test: tests/unit/test_ops_secrets_prepare.py::test_interrupted_transaction_requires_recovery

#### Scenario: Publication loses the rename result

- **WHEN** a rename completes but the writer cannot confirm the new file identity
- **THEN** preparation MUST retain the encrypted backups and refuse other operations until the operator reconciles the transaction
- Test: tests/unit/test_ops_secrets_prepare.py::test_lost_rename_acknowledgement_keeps_recovery_fence

#### Scenario: Issue a device

- **WHEN** a merged `issue-device` request is prepared
- **THEN** the targets share one new device identity, only the selected secrets documents change alongside the generation marker and prepared request, the registry stores the recipient, and the tree passes the ops pull request rule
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
- **THEN** the job tests delivery to the new key, adds only `delivery_recipient` to the device on every host and permits delivery or rotation after merge without a deploy
- Test: tests/unit/test_ops_secrets_prepare.py::test_set_recipient_records_the_key_and_changes_no_credential
- Test: tests/unit/test_ops_secrets_prepare.py::test_set_recipient_lets_a_rotation_through
- Test: tests/unit/test_ops_secrets_prepare.py::test_set_recipient_writes_every_host_of_a_shared_device

#### Scenario: Refused recipient change

- **WHEN** a `set-recipient` request names an absent or inactive device, a device that has a recipient, or targets that differ from its hosts
- **THEN** preparation fails with its category and no file changes
- Test: tests/unit/test_ops_secrets_prepare.py::test_set_recipient_refusals_leave_ciphertext_unchanged
- Test: tests/unit/test_ops_secrets_prepare.py::test_set_recipient_targets_must_equal_the_device_hosts

### Requirement: REQ-OPSWF-ENCRYPTED-DELIVERY — Client configurations leave CI only as age ciphertext

A merged `deliver-device` request MUST make the `ops-delivery` job build the client configuration of each selected active device from the merged encrypted documents in memory and encrypt it to the `delivery_recipient` of the device before anything is written. The job MUST write only strict age-armored files for the selected transports, MUST run the ciphertext check before it uploads them, and MUST upload them only as an Actions artifact with a retention of at most 3 days. A file that is not age ciphertext MUST fail the job. The job MUST NOT print a configuration, URL or QR code, and MUST NOT write plaintext to the workspace, an artifact or a log. A device without a recipient or an inactive device MUST be refused, and the targets MUST cover every host of each selected device.

Delivery MUST publish the complete checked directory in one rename and leave the destination empty after a failed batch. Batch delivery MUST preserve the case and exact spelling of each registry name that matches `[A-Za-z0-9_-]{1,64}`. Explicit request parameters MUST still restrict device names to `[a-z0-9][a-z0-9-]{0,31}`. The file name MUST match the transport.

| Transport | Encrypted file |
| --- | --- |
| REALITY and Hysteria2 | `<device>.json.age` |
| XHTTP | `<device>.xray.json.age` |
| AmneziaWG | `<device>.<provider>.<env>.awg.conf.age` |
| Naive | `<device>.<provider>.<env>.naive.txt.age` |

#### Scenario: Deliver all formats for a device

- **WHEN** the selected hosts support only XHTTP or require several formats
- **THEN** CI delivers native Xray for XHTTP and includes every other required file in the same batch
- Test: tests/unit/test_ops_client_delivery.py::test_xhttp_only_profile_delivers_native_xray
- Test: tests/unit/test_ops_client_delivery.py::test_mixed_profiles_deliver_each_native_format

#### Scenario: Rotate a device with an existing registry name

- **WHEN** a device such as `Phone_1` has an active registration, a sing-box profile and a valid recipient
- **THEN** rotation and batch delivery produce `Phone_1.json.age` with the new credentials, and the upload check accepts it
- Test: tests/unit/test_ops_client_delivery.py::test_rotation_delivers_existing_registry_names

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

The `scheduled` workflow MUST run every day without a request. It MUST run a drift `tofu plan` for every root that has tfvars in the ops repository, and verify with the acceptance checks for every host that has deploy inputs. A non-empty drift plan or a failed verify MUST fail its job, so that GitHub notifies the operator. The run MUST record one receipt that names each check, its target and its outcome, and the receipt MUST fail when any check failed. Scheduled verification MUST use the separate authenticated probe unit. It MUST NOT restart services, recover transports, update recovery budgets or send watchdog notifications.

#### Scenario: Verify with a full failure budget

- **WHEN** scheduled verification observes an authenticated probe failure with the recovery threshold already reached
- **THEN** it reports failure and leaves service recovery and budget state unchanged
- Test: tests/unit/test_watchdog_protocol_probe.py::test_probe_only_uses_authenticated_round_trip_without_changing_recovery_budget
- Test: tests/unit/test_watchdog_templates.py::test_scheduled_verification_uses_a_separate_bounded_probe_service

#### Scenario: Drift found

- **WHEN** a provider resource changed outside OpenTofu
- **THEN** the drift job of that root fails and the receipt names the root
- Test: tests/unit/test_ops_ci_tofu.py::test_drift_fails_on_any_change_and_names_the_root
- Test: tests/unit/test_ops_execution.py::test_scheduled_run_records_every_check_and_fails_on_any_failure

### Requirement: REQ-OPSWF-RECEIPTS — Every run leaves a readable receipt

Each run MUST record its request ID, operation, targets, public repository revision, run URL and outcome on the `ops-receipts` branch. Only the executor deploy key MAY write that branch. A receipt MUST NOT contain a secret value or a token-bearing or foreign run URL. A request ID reused with other content MUST be refused, and a concurrent writer MUST NOT replace the first record.

A success MUST require exactly one successful result per planned job in the current attempt across all pages. The merge workflow MUST use the routed targets, with one job per request for offline preparation or delivery. The scheduled workflow MUST use the committed tfvars and deploy inputs. Missing, duplicate, unexpected, skipped or cancelled results MUST prevent success. A skipped job that no routed request planned, such as the placeholder GitHub keeps for an empty matrix, MUST NOT count as unexpected.

#### Scenario: Empty matrices beside a routed request

- **WHEN** every planned job of a deploy succeeded and the workflow's empty plan, apply and dry-run matrices left skipped placeholder jobs
- **THEN** the workflow records a successful outcome, and an unplanned job that ran still prevents it
- Test: tests/unit/test_ops_execution.py::test_merge_receipt_ignores_only_skipped_unplanned_jobs

#### Scenario: Incomplete results

- **WHEN** only one of two planned jobs is present and it succeeded
- **THEN** the workflow cannot record a successful outcome
- Test: tests/unit/test_ops_execution.py::test_merge_receipt_requires_complete_exact_job_matrix
- Test: tests/unit/test_ops_execution.py::test_scheduled_receipt_checks_committed_matrix
- Test: tests/unit/test_ops_execution.py::test_matrix_results_are_scoped_to_the_current_attempt

#### Scenario: Concurrent writers

- **WHEN** two runs record the same request at the same time
- **THEN** the first record stays
- Test: tests/unit/test_ops_execution.py::test_concurrent_writer_keeps_the_first_record
- Test: tests/unit/test_ops_execution.py::test_receipt_refuses_token_bearing_or_foreign_run_urls
- Test: tests/unit/test_ops_execution.py::test_request_id_reuse_with_other_content_is_refused

### Requirement: REQ-OPSWF-DELIVERY-PREFLIGHT — Confirm delivery before replacing credentials

The request validator MUST verify each classic or hybrid recipient with age for both `issue-device` and `set-recipient`. Before the first encrypted document changes, issuance, recipient registration and rotation MUST build and encrypt every affected artifact in memory using the delivery code. Each selected REALITY outbound MUST carry a nonzero 32-byte public key in canonical unpadded base64url form. Preparation MUST discard the trial ciphertext. Delivery MUST use sing-box for REALITY and Hysteria2, native Xray for XHTTP, and a separate file per node for AmneziaWG or Naive. It MUST refuse a profile that lacks a usable route. It MUST NOT issue a RIPDPI bundle without address admission.

#### Scenario: An invalid recipient has the expected length

- **WHEN** the checksum of a classic or hybrid key is wrong
- **THEN** validation refuses the request without logging the recipient
- Test: tests/unit/test_validate_ops_request.py::test_wrong_checksum_refused_before_issuance

#### Scenario: A selected profile cannot be delivered

- **WHEN** a stored recipient, a renderer or encryption fails
- **THEN** the encrypted documents and prepared request set stay unchanged and delivery publishes no partial batch
- Test: tests/unit/test_ops_secrets_prepare.py::test_invalid_recipient_blocked_before_preparation
- Test: tests/unit/test_ops_secrets_prepare.py::test_invalid_reality_material_cannot_pass_offline_issue
- Test: tests/unit/test_ops_secrets_prepare.py::test_set_recipient_requires_deliverable_configuration
- Test: tests/unit/test_ops_client_delivery.py::test_rotation_and_delivery_refuse_invalid_second_recipient
- Test: tests/unit/test_ops_client_delivery.py::test_undeliverable_rotation_preserves_every_encrypted_authority

#### Scenario: Rotation includes native transports

- **WHEN** the device uses P1, P2 or a combined profile
- **THEN** the device can open each applicable file and recover the new credentials for every selected node
- Test: tests/unit/test_ops_client_delivery.py::test_issuance_and_rotation_deliver_each_enabled_transport

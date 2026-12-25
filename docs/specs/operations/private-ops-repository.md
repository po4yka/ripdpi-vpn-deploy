# operations/private-ops-repository Specification

Covers: `scripts/validate-ops-repo.py`, `scripts/validate-ops-environments.py`, `scripts/validate-ops-request.py`, `scripts/ops_deploy_inputs.py`, `scripts/operator-kit.py`, `templates/ops-repo/.github/workflows/content.yml`

## Purpose
Define the private ops repository that holds sensitive, non-secret operator configuration, pins the public deployment repository by commit SHA, and replaces the workstation-only operator kit as the shared source for CI and cloud sessions.

## Requirements

### Requirement: REQ-OPSREPO-PIN — The public repository is pinned by full SHA

The ops repository MUST record the public repository URL and a 40-character commit SHA in `upstream.lock`. Workflows MUST check out exactly that SHA. A branch name, tag or short SHA MUST fail validation. A SHA that is not on the public `main` branch MUST fail the pull request check, the push run and the scheduled run before a job with credentials starts.

#### Scenario: Pin is a branch name

- **WHEN** `upstream.lock` contains `main` instead of a SHA
- **THEN** `scripts/validate-ops-repo.py` exits non-zero and names the field

#### Scenario: Pin is not on the public main branch

- **WHEN** `upstream.lock` names a commit of a side branch or a fork
- **THEN** the pin step refuses it and no code of that commit runs
- Test: tests/unit/test_ops_content_workflow.py::test_pin_must_be_on_the_public_main_branch
- Test: tests/unit/test_ops_content_workflow.py::test_content_check_holds_no_secret_and_gates_every_credentialed_push_job

#### Scenario: Pin bump

- **WHEN** a pull request changes the SHA in `upstream.lock`
- **THEN** the `pr-preview` workflow reads the pin from the trusted base revision and runs no credentialed preview of the new pin before the operator merges it

### Requirement: REQ-OPSREPO-NO-PLAINTEXT — No plaintext secret enters the ops repository

The ops repository MUST NOT contain an age identity, SSH private key, provider token, decrypted SOPS document, OpenTofu state or saved plan. Every `*.sops.yaml` file MUST carry SOPS metadata with only the recipients in the committed recipient policy. The validator and gitleaks MUST run on every pull request and push. The `content` workflow runs them without secrets, and gitleaks reads every new commit of a pull request and the complete history of `main`, not only the last tree.

#### Scenario: Decrypted file committed

- **WHEN** a commit adds a YAML file with deployment secret keys and no `sops` metadata
- **THEN** the validator fails and the pull request cannot merge

#### Scenario: Private key committed

- **WHEN** a file contains `AGE-SECRET-KEY-` or an OpenSSH private key header
- **THEN** the validator fails and prints the path, never the content

#### Scenario: Secret added and removed in one pull request

- **WHEN** one commit of the range adds a secret and a later commit removes it
- **THEN** the history scan fails and does not print the secret
- Test: tests/unit/test_ops_content_workflow.py::test_every_new_commit_is_scanned_without_printing_the_secret

#### Scenario: A later push after a failed check

- **WHEN** a commit on `main` contains a secret and the next push changes an unrelated file
- **THEN** the check fails again and no job of `merge-execute` with credentials starts
- Test: tests/unit/test_ops_content_workflow.py::test_a_later_push_does_not_forget_a_secret_on_main

#### Scenario: A device preparation updates the fleet generation

- **WHEN** a pull request adds a prepared request or changes `config/device-generation`
- **THEN** the validator MUST require the corresponding source operation, its new prepared `none` request, the matching generation pointer and one or more encrypted device documents. It MUST refuse any other change in that batch.
- Test: tests/unit/test_ops_secrets_prepare.py::test_prepared_branch_requires_generation_and_exact_paths
- Test: tests/unit/test_ops_secrets_prepare.py::test_prepared_tree_passes_the_ops_pull_request_rule

### Requirement: REQ-OPSREPO-KIT-MAP — Every kit item has one destination

Each item class of the operator kit layout MUST map to exactly one authority: the ops repository, the B2 recovery prefix, a GitHub environment secret, the operator password manager, or temporary storage only. The catalog MUST record the destination of each entry. Operator break-glass identities MUST NOT be stored in the ops repository or in GitHub.

#### Scenario: Catalog entry without destination

- **WHEN** a catalog entry has no `authority` value from the allowed set
- **THEN** the validator fails

### Requirement: REQ-OPSREPO-KIT-RESTORE — A sealed kit can be restored without the old machine

`make operator-kit ACTION=restore` MUST need only the sealed archive, the recorded SHA-256 of the kit origin, the age identity and an output path. Each archive MUST contain the random origin file of the kit, and a restore MUST compare that file with the recorded SHA-256, because age encryption does not prove who made an archive. The SHA-256 MUST stay the same for all scheduled backups of one kit: a backup MUST refuse an empty, damaged, missing or replaced origin file. The restore MUST check every member against the manifest before it writes the output, create private directories and files, and refuse an existing output. A refusal MUST name its category and MUST leave no partial output.

#### Scenario: Restore on a new machine

- **WHEN** the operator restores a sealed archive to a new path
- **THEN** the kit has mode-0700 directories and mode-0600 files, and it can be sealed again
- Test: tests/unit/test_operator_automation.py::test_make_restores_a_private_kit_that_can_be_sealed_again

#### Scenario: Refused restore

- **WHEN** the output exists, the archive is damaged, the SHA-256 is missing or the identity file is not private
- **THEN** the command names the reason and changes nothing
- Test: tests/unit/test_operator_automation.py::test_refused_restore_names_the_reason_and_leaves_nothing

#### Scenario: Archive from another person

- **WHEN** the bucket holds a valid archive for the same recipient with another origin file or without one
- **THEN** the restore stops with `archive-origin-mismatch` or `kit-origin-invalid` and writes nothing
- Test: tests/unit/test_operator_automation.py::test_restore_refuses_a_valid_archive_from_another_origin

#### Scenario: Machine lost after a scheduled backup

- **WHEN** the operator recorded the SHA-256 at the first backup and restores a later one
- **THEN** the recorded SHA-256 accepts it
- Test: tests/unit/test_operator_automation.py::test_recorded_origin_accepts_every_later_backup

#### Scenario: Origin file lost or left empty

- **WHEN** the origin file is empty, missing or different after a backup recorded it
- **THEN** the next audit and backup refuse, and no archive is made
- Test: tests/unit/test_operator_automation.py::test_backup_refuses_a_damaged_or_replaced_origin

### Requirement: REQ-OPSREPO-PUBLIC-HYGIENE — Operator data stays out of the public repository

Node addresses, inventories, tfvars values, receipts and deploy output MUST appear only in the private ops repository and its workflow logs. The public repository template and docs MUST use placeholders only.

#### Scenario: Template review

- **WHEN** `templates/ops-repo/` is rendered for documentation
- **THEN** it contains no address, account ID or hostname other than documentation placeholders

### Requirement: REQ-OPSREPO-ROLLBACK — The MacBook kit stays usable until cut-over is verified

The migration MUST keep the existing `secrets/local/` kit unchanged until the ops repository clone, used through `.fleet.mk`, produces the same rendered inventory and the same `make dry-run` input set as the kit. Plan, inventory generation and the deploy controller MUST honor the selected external input paths through the normal Make targets.

#### Scenario: Import mismatch

- **WHEN** the rendered inventory from the ops repository differs from the kit's
- **THEN** cut-over stops and the kit remains the authority

#### Scenario: Separate checkouts

- **WHEN** both checkouts contain different fixture inputs and the ops paths are selected
- **THEN** the CLI receives the ops tfvars, inventory generation writes the selected INI file and the deploy controller validates and selects its hosts

### Requirement: REQ-OPSREPO-MERGE-GATE — Only the operator can land changes

Before operator inputs are imported, the effective rules of the default branch MUST block deletion, force pushes and direct updates and require a pull request, a direct push by the operator MUST be refused, and the operator MUST be able to merge a pull request. The workflow-token refusal is proven under `REQ-CIID-MERGE-GATE` once Actions run.

#### Scenario: Private repository cannot enforce the merge gate

- **WHEN** the effective rules allow a direct update of the default branch, or the operator cannot merge
- **THEN** the migration stops before cut-over, credential provisioning or state migration

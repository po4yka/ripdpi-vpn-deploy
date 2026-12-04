---
task_id: SCR-1796032247444463
change: scr-1796032247444463-package-operator-scripts-safe-io
commit_sha: null
local: required
local_evidence: null
remote_ci: required
remote_ci_evidence: null
dry_run: not_applicable
dry_run_evidence: No step changes the deploy controller or rendered deployment input.
staging: not_applicable
staging_evidence: No step changes a host, a role file or a node-copied script.
live: not_applicable
live_evidence: No production change; entry-point paths and outputs stay the same.
client: not_applicable
client_evidence: No client contract or bundle changes.
artifact: not_applicable
artifact_evidence: No release artifact is produced.
---

# Verification

Evidence is recorded per step when it lands. Step 1 (`SCR-1796034447782518`) adds
`scripts/opslib/` and its tests; no caller changes. Step 2 (`SCR-1796034908729619`)
adds `tests/script_loader.py` and moves three tests to it. Step 3 (`SCR-1796035056688569`)
moves the `atomic_json` writers of the four liveness and REALITY monitors to
`safe_io.write_private`; `tests/unit/test_safe_io.py` checks each migrated
writer for mode, content, no leftover file and symlink refusal. Step 4
(`SCR-1796035219749012`) moves the private writers of `ops_deploy_inputs.py`
(`create_private`), `porkbun-import-blocks.py` and
`observability-staging-acceptance.py` (`write_private`);
`tests/unit/test_porkbun_import_blocks.py` checks that a failed write keeps the
previous file. `backup-configure.py` (run on the node) and
`observability-contract.py` (stricter own writer) stay, as `design.md` records;
`tests/unit/test_safe_io.py` refuses an `opslib` import in every `scripts/` file
that an Ansible file names with a `../scripts/` path, directly or through a
literal `loop` (45 files, which include 26 of the inventory's 27 node-copied
files; the 27th, `recovery.py`, is a controller script, see `design.md` D5).
Step 5 (`SCR-1796035525942440`) moves `atomic` in
`real-vps-awg-nat-rotation.py` to `write_private`;
`tests/unit/test_real_vps_awg_nat_provisioning.py` checks its mode and its
refusal of a symlinked target. `real-vps-awg-nat.py` stays, because the AWG
lane installs it alone; the `opslib` guard now also covers files that an
`install` command in a workflow or a `scripts/*.sh` file copies. Step 6
(`SCR-1796036106700332`) moves the create-new writers of both cleanup guards,
the retirement client and `prepare-observability-staging.py` to
`create_private`, and `staging_lifecycle._atomic` and the materialized output
to `write_private`; `tests/unit/test_prepare_observability_staging.py` checks
that a failed private write leaves no partial file, and the existing guard,
lifecycle, destroy and retirement tests cover the rest. The three writers that
`design.md` names stay. Step 7 (`SCR-1796037645580328`), batch 1, moves the
duplicate-key hooks of `deploy-controller.py`, `tailnet-network-promotion.py`,
`ssh-ownership.py` and `sshd-promotion-proof.py` to `safe_io.unique_object`.
The node program text in `deploy-controller.py` keeps its own guard.
`tests/unit/test_ssh_ownership_controller.py` checks that a repeated key in the
configuration or the contexts document refuses before host access. The
existing duplicate-key tests of the deploy controller, the network promotion,
the promotion proof and the Tailnet bootstrap cover the rest. Tests that copy
the scripts into a temporary tree now also copy `scripts/opslib`. Batch 2
moves the guard of `device_lifecycle_publishers.py` to `safe_io.unique_object`,
and `device_migration_receipt.unique_object` now calls it and keeps the
`duplicate-migration-field` category; `tests/unit/test_device_migration_receipt.py`
checks that category. `device_lifecycle_probe_worker.py` keeps its own guard,
and the `opslib` guard test in `tests/unit/test_safe_io.py` now also covers a
script whose source another script reads and sends to a host. Batch 3 moves
the guards of `fleet_rotation.py` and `network-exposure-review-controller.py`
to `safe_io.unique_object`; `install_liveness_sentinel._pairs` calls it and
keeps the `duplicate-field` category for its JSON and YAML loaders. New tests
in `test_fleet_rotation.py`, `test_install_liveness_sentinel.py` and
`test_network_exposure_review_controller.py` check that a repeated key with
the same value refuses; each one fails when the shared guard is replaced by
`dict`. `fleet_inspection.py` keeps its own guard, and the `opslib` guard test
now also covers a module whose `Path(<module>.__file__)` source a script reads.
Batch 4 moves the guard of `ops_deploy_inputs.py` to `safe_io.unique_object`;
`operator_private.unique` and `prepare-disposable-promotion-intent._unique`
call it and keep the `duplicate-json-key` and `intent-input-refused`
categories. `tests/unit/test_operator_maintenance.py` and
`tests/unit/test_ops_deploy_inputs.py` already refuse a repeated key whose
values differ; the duplicate case of
`tests/unit/test_prepare_disposable_promotion_intent.py` now repeats a key of
the valid configuration with the same value, so only the guard can refuse it.
Batch 5 moves the guards of `observability-contract.py` and
`prepare-observability-pki.py` to `safe_io.unique_object`, and
`recovery_io.unique` calls it and keeps the `duplicate-key` category for its
five importers. The existing duplicate cases of
`tests/unit/test_observability_contract.py`,
`tests/unit/test_observability_private_pki.py` and
`tests/unit/test_recovery_io.py` repeat a key with the same value; each one
fails when the shared guard is replaced by `dict`.
`tests/unit/test_observability_topology.py` now also copies `scripts/opslib`.
This completes step 7. Step 8 (`SCR-1796039607224063`) moves
`authenticated_http.py` to `scripts/opslib/` and changes its 7 importers and
its test to `opslib.authenticated_http`. `NoRedirect` and `open_no_redirect`
take an optional error class and message; without them urllib still raises
`HTTPError`. The handlers of `ci-orphan-sweep.py`, `ci_tailnet_api.py`,
`observability-staging-acceptance.py`, `observability-staging-cleanup.py`,
`operator-kit.py` and `staging-cleanup-guard.py` now use it and keep their
categories. `backup-storage-grant.py` and `wait-public-tls-dns.py` keep their
handlers, because an Ansible task names them by path (the `opslib` guard
refuses the import), and so do the handlers in program text sent to a node.
`tests/unit/test_ci_real_deploy.py` now sends the enrollment request to a
local server that answers with a redirect.

## Requirement evidence

| Requirement | Execution step | Evidence | Result |
|---|---|---|---|
| REQ-SCRIPT-ENTRY-PATHS | SCR-1796034447782518 | step 1 adds files only (`git diff --name-status origin/main HEAD`: 3 added, 2 notes modified); recheck after every later step | pending |
| REQ-SCRIPT-LIBRARY-PACKAGE | SCR-1796034447782518 | `scripts/opslib/__init__.py` added; `tests/unit/test_safe_io.py` imports `from opslib import safe_io`; `git grep opslib -- ansible terraform vpnd` finds nothing | passed |
| REQ-SAFE-PRIVATE-WRITE | SCR-1796034447782518 | `mise exec -- python3 -m pytest tests/unit/test_safe_io.py`: 27 passed; mutants removing directory fsync, parent `O_NOFOLLOW` or cleanup each fail a test | passed |
| REQ-SAFE-PUBLISH-MODES | SCR-1796034447782518 | `tests/unit/test_safe_io.py`: no-replace and create-new refusals keep the existing target; returned status equals the published file | passed |
| REQ-SAFE-JSON-UNIQUE | SCR-1796034447782518 | `tests/unit/test_safe_io.py`: caller error class raised, key absent from the message, parse failures mapped | passed |
| REQ-SAFE-NO-REDIRECT | SCR-1796039607224063 | `tests/unit/test_authenticated_http.py` with a local redirect server: a selected error class is raised for 301, 302, 303, 307 and 308 and the `Location` target receives no request; the GitHub client gets the `HTTPError` for the status | passed |
| REQ-SCRIPT-TEST-LOADER | SCR-1796034908729619 | `tests/unit/test_script_loader.py`: two loads are separate modules, registration only on request; `test_list_container_images.py`, `test_security_runtime_build.py` and `test_render_snapshots.py` use `load_script` and pass | passed |

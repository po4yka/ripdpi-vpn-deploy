# Inventory of `scripts/` at `e9e905c5`

This file is generated output, not hand-written. Script M6 in `design.md`
produced the table (`python3 m6_classify.py --markdown`), and script M7 marked
the rows that Ansible copies to a node. Run both from the repository root to
reproduce it at another commit.

Classes:

- **entry**: a `.sh` file, or a `.py` file with a `__main__` guard or the
  executable bit, that an operator surface names (Makefile, workflow, cron
  installer, systemd unit, document, skill, hook, Ansible, Terraform, `vpnd`)
  or that a sibling script runs by path. Its path is an operator contract.
- **library**: imported by module name, loaded by path, or sourced by
  production code (a sibling script, a role file or `vpnd`), and not an entry.
- **entry+library**: both. Production code imports or loads a file that is
  also run directly.
- **other**: `ansible_task_timing.py` and `ansible_check_statistics.py` are
  Ansible callback plugins; `deploy-controller.py` copies them by file name.
- **test-only**: only tests and task records name it.
- **node-copied**: Ansible copies the file to a node (27 files). Such a file
  must stay self-contained, or travel with every module it imports.

Totals: 195 entry, 49 entry+library, 47 library, 2 other, 1 test-only
(294 files). Two `entry` shell scripts are left out of the table below: their
names carry labels that the repository naming rule does not allow in new text.
Both are run by Make targets and the cron installer; M6 prints them.

Caller kinds count distinct files: `make` (the Makefile), `ci` (workflows and
composite actions), `hooks` (`.pre-commit-config.yaml`), `scheduler` (cron
installer, `scripts/systemd/`, `scripts/tmpfiles.d/`), `docs`, `notes`
(`CLAUDE.md`, `AGENTS.md`, `DESIGN-NOTES.md`), `skills`, `ansible`,
`terraform`, `vpnd`, `sibling` (another file in `scripts/`), `tests`,
`planning` (task records and OpenSpec changes) and `other:<top folder>`.
The last column lists at most three production loaders.

| File | Class | Callers (kind:files) | Loaded by (production) |
|---|---|---|---|
| `address_admission.py` | entry+library | docs:2, notes:1, other:contract:1, sibling:2, tests:7 | `client_payload.py`, `issue_sub_token.py` |
| `age-recovery-combine.sh` | entry | docs:3, sibling:1, tests:1 |  |
| `age-recovery-split.sh` | entry | docs:2, tests:1 |  |
| `ansible_check_statistics.py` | other | sibling:1 |  |
| `ansible_task_timing.py` | other | docs:1, notes:1, sibling:1, tests:1 |  |
| `asn-drift.sh` | entry | docs:3, make:1, notes:1, planning:3, scheduler:1, sibling:1, tests:1 |  |
| `audit-log.sh` | entry | docs:1, make:1, notes:2, planning:1, sibling:15, skills:1, tests:9 |  |
| `audit-permissions.sh` | entry | make:1, planning:3, tests:1 |  |
| `authenticated_http.py` | library | notes:1, sibling:7, tests:1 | `check-amneziawg-arm64-upstream.py`, `check-vultr-control-plane.py`, `device_lifecycle_io.py` +4 |
| `awg_client.py` | entry+library | make:1, notes:1, sibling:6, tests:17 | `client_payload.py`, `device_lifecycle_credentials.py`, `device_lifecycle_probe.py` +1 |
| `awg_device_binding.py` | entry+library | ansible:1, notes:1, planning:1, sibling:11, tests:23 | `awg_client.py`, `client_payload.py`, `device_lifecycle_credentials.py` +8 |
| `awg_uplink.py` | entry | ansible:1, planning:4, tests:2 |  |
| `backup-configure.py` | entry | ansible:1, make:1, planning:1, tests:2 |  |
| `backup-storage-grant.py` | entry | ansible:1, docs:1, planning:2, tests:1 |  |
| `backup-tf-state.sh` | entry | docs:3, make:1, notes:2, planning:8, sibling:1, tests:2 |  |
| `blue-green.sh` | entry | docs:3, make:1, planning:11, sibling:2, tests:8 |  |
| `bootstrap-secrets.sh` | entry | docs:4, make:1, notes:1, other:secrets:1, planning:14, sibling:1, tests:6 |  |
| `bootstrap-tailnet.py` | entry+library | make:1, notes:1, planning:6, sibling:2, tests:1 | `inspect-tailnet-bootstrap.py`, `render-console-bootstrap.py` |
| `bootstrap_readiness.py` | entry+library | notes:3, planning:9, sibling:27, tests:13 | `bootstrap-tailnet.py`, `check-engine-interop.py`, `check-prereqs.py` +23 |
| `build-native-naive-test.sh` | entry | make:1, notes:2, planning:1 |  |
| `build-native-transport-semantics.sh` | entry | make:1, notes:1, tests:1 |  |
| `build-real-vps-awg-nat-source-bundle.sh` | entry | ansible:1, docs:1, sibling:1, tests:3 |  |
| `build-security-runtimes.py` | entry | make:1, tests:1 |  |
| `build-vpnd-package.py` | entry+library | ci:1, make:1, notes:1, sibling:1, tests:2 | `check-vpnd-package.py` |
| `bundle_health.py` | library | planning:2, sibling:1, tests:5 | `client_payload.py` |
| `burn-check.sh` | entry | docs:6, make:1, notes:2, planning:3, scheduler:1, sibling:1, tests:2 |  |
| `cascade-classifier-proxy.py` | entry, node-copied | ansible:5, planning:2, tests:5 |  |
| `cascade-classifier.py` | entry, node-copied | ansible:5, tests:1 |  |
| `cascade-leg-probe.py` | entry, node-copied | ansible:4, docs:3, planning:2, tests:3 |  |
| `cascade_classifier_lib.py` | library, node-copied | ansible:4, planning:1, sibling:2, tests:2 | `cascade-classifier-proxy.py`, `cascade-classifier.py` |
| `check-amneziawg-arm64-upstream.py` | entry | ci:1, planning:1, tests:2 |  |
| `check-amneziawg-arm64-version-floor.py` | entry | make:1, tests:1 |  |
| `check-ansible-galaxy-updates.py` | entry | ci:1, notes:2, tests:1 |  |
| `check-bootstrap-guard-plan.py` | entry | docs:1, tests:1 |  |
| `check-cascade-attestation.py` | entry | ansible:1, docs:1, terraform:3, tests:2 |  |
| `check-cascade-leg-health.py` | entry+library | ansible:1, docs:2, planning:2, sibling:1, tests:3 | `bundle_health.py` |
| `check-certs.sh` | entry | docs:2, make:1, notes:2, planning:3, sibling:4, tests:5 |  |
| `check-ci-deploy-gate.py` | entry | make:1, planning:2, tests:1 |  |
| `check-ci-results.py` | entry | ci:1, planning:1, tests:1 |  |
| `check-deploy-profile.py` | entry | ansible:2, docs:1, hooks:1, make:1, notes:2, planning:22, tests:1 |  |
| `check-engine-interop.py` | entry | ci:1, tests:1 |  |
| `check-hoster-placement.py` | entry | make:1, tests:1 |  |
| `check-ip-reputation.sh` | entry | docs:2, make:1, planning:3, scheduler:1, tests:1 |  |
| `check-listener-collisions.py` | entry | ansible:1, notes:2, planning:2, tests:1 |  |
| `check-listener-contract.py` | entry | ansible:1, planning:4, tests:3 |  |
| `check-liveness-profile-compatibility.py` | entry | make:1, planning:6, tests:2 |  |
| `check-pr-title.py` | entry | ci:1, planning:4, tests:1 |  |
| `check-prereqs.py` | entry | docs:1, make:1, tests:2 |  |
| `check-pytest-shards.py` | entry | ci:1, tests:1 |  |
| `check-secrets-coverage.py` | entry | ansible:3, ci:1, docs:1, hooks:1, make:1, notes:1, other:requirements.in:1, planning:21, sibling:1, skills:1, tests:4 |  |
| `check-singbox-client-compatibility.py` | entry+library | ci:2, planning:12, sibling:1 | `check-liveness-profile-compatibility.py` |
| `check-singbox-killswitch.py` | entry | docs:3, make:1, notes:2, planning:1, tests:2 |  |
| `check-templates-render.py` | entry | ci:1, docs:2, hooks:1, make:1, other:requirements.in:1, planning:7, sibling:2, tests:24 |  |
| `check-tf-plan.sh` | entry | ci:1, docs:1, notes:5, planning:4, sibling:2, tests:3 |  |
| `check-transport-activation.py` | entry | make:1, tests:1 |  |
| `check-vpnd-dependencies.py` | entry | make:1 |  |
| `check-vpnd-mutation-results.py` | entry | make:1, sibling:1, tests:1 |  |
| `check-vpnd-package.py` | entry | ci:1, make:1, notes:1, planning:2 |  |
| `check-vpnd-test-transfer.py` | entry | make:1, planning:1, tests:1 |  |
| `check-vultr-control-plane.py` | entry | notes:1, planning:1, sibling:1, tests:3 |  |
| `check-xray-breaking-changes.py` | entry | ci:1, docs:4, hooks:1, make:1, notes:1, other:requirements.in:1, skills:1, tests:2 |  |
| `check-xray-version-pin.py` | entry | ansible:1, docs:1, planning:3, tests:1 |  |
| `ci-bootstrap-secrets.sh` | entry | ansible:5, docs:2, planning:12, scheduler:1, sibling:1, tests:5 |  |
| `ci-liveness-sentinel.py` | entry | sibling:1, tests:1 |  |
| `ci-real-deploy.py` | entry | ci:1, docs:1, planning:9, sibling:1, tests:3 |  |
| `ci-ssh-seed.py` | entry | planning:4, sibling:1, tests:2 |  |
| `ci_deployment.py` | library | sibling:3, tests:3 | `ci-real-deploy.py`, `deploy-controller.py`, `disposable_promotion.py` |
| `ci_tailnet_api.py` | library | sibling:1, tests:1 | `ci-real-deploy.py` |
| `client-drift.py` | entry | make:1, planning:5, tests:2 |  |
| `client_delivery_identity.py` | library | planning:1, sibling:4, tests:3 | `client-drift.py`, `device_lifecycle.py`, `device_migration.py` +1 |
| `client_payload.py` | entry+library | docs:3, notes:2, planning:38, sibling:16, tests:16 | `check-hoster-placement.py`, `check-transport-activation.py`, `client-drift.py` +11 |
| `cloud-init-restart-acceptance.py` | entry | docs:1, tests:1 |  |
| `cloud-init-schema-container.py` | entry | make:1, planning:1, tests:1 |  |
| `cloud_promotion_scope.py` | library | planning:5, sibling:1, tests:1 | `recovery_promotion.py` |
| `configure-repository.py` | entry | docs:1, make:1, planning:6, tests:1 |  |
| `console_bootstrap_guest.py` | entry+library | sibling:1, tests:2 | `render-console-bootstrap.py` |
| `cron-log.sh` | entry | scheduler:1 |  |
| `decrypt-secrets.sh` | entry | docs:2, make:1, notes:1, planning:3, sibling:3, skills:1, tests:6 |  |
| `deploy-controller.py` | entry+library | docs:1, make:1, notes:1, planning:28, sibling:3, tests:7, vpnd:1 | `check-certs.sh`, `device_lifecycle_io.py`, `device_migration_io.py` |
| `deploy-source-identity.sh` | entry | ci:1, docs:2, make:1, notes:1, planning:1, sibling:11, tests:11 |  |
| `deployment_silence.py` | library | planning:2, sibling:2, tests:3 | `deploy-controller.py`, `device_lifecycle_io.py` |
| `destroy.sh` | entry | docs:2, make:1, notes:5, planning:9, sibling:3, terraform:1, tests:5 |  |
| `device-lifecycle.py` | entry | make:1, tests:1 |  |
| `device-migration.py` | entry | make:1, sibling:2, tests:3 |  |
| `device_lifecycle.py` | library | planning:3, sibling:1, tests:2 | `device-lifecycle.py` |
| `device_lifecycle_credentials.py` | library | planning:1, sibling:1, tests:4 | `device_lifecycle.py` |
| `device_lifecycle_io.py` | library | planning:7, sibling:1, tests:2 | `device-lifecycle.py` |
| `device_lifecycle_probe.py` | library | planning:3, sibling:1, tests:3 | `device_lifecycle.py` |
| `device_lifecycle_probe_worker.py` | entry+library | planning:1, sibling:1, tests:3 | `device_lifecycle_io.py` |
| `device_lifecycle_publishers.py` | library | sibling:1, tests:1 | `device_lifecycle_io.py` |
| `device_migration.py` | library | sibling:4, tests:3 | `client-drift.py`, `device-migration.py`, `device_lifecycle.py` +1 |
| `device_migration_credentials.py` | library | planning:1, sibling:1, tests:1 | `device_migration.py` |
| `device_migration_errors.py` | library | sibling:6, tests:1 | `device-migration.py`, `device_migration.py`, `device_migration_inventory.py` +3 |
| `device_migration_inventory.py` | entry | sibling:1, tests:3 |  |
| `device_migration_io.py` | library | planning:1, sibling:8, tests:7 | `device-migration.py`, `device_lifecycle.py`, `device_lifecycle_io.py` +5 |
| `device_migration_receipt.py` | library | sibling:3, tests:2 | `device_lifecycle_io.py`, `device_migration.py`, `device_migration_io.py` |
| `device_migration_route.py` | entry+library | sibling:1, tests:1 | `device_migration_io.py` |
| `device_runtime_context.py` | entry | ansible:1, tests:3 |  |
| `diff-secrets.sh` | entry | make:1, notes:1, tests:2 |  |
| `disposable_liveness_executor.py` | entry+library | make:1, planning:5, sibling:7, tests:4 | `disposable_promotion.py`, `install_liveness_sentinel.py`, `protocol-liveness.py` +4 |
| `disposable_promotion.py` | library | docs:1, planning:3, sibling:6, tests:3 | `deploy-controller.py`, `prepare-disposable-promotion-intent.py`, `recovery_promotion.py` +3 |
| `docs-reference.py` | entry | make:1, notes:2, planning:1, tests:3 |  |
| `doh-lookup.py` | entry | notes:1, planning:3, sibling:2, tests:2 |  |
| `drift-since-tag.sh` | entry | ci:1, docs:1, make:1, planning:5, tests:2 |  |
| `emit-awg.sh` | entry | docs:3, make:1, planning:10, sibling:1, tests:4 |  |
| `emit-bundle.sh` | entry | docs:3, make:1, notes:2, other:contract:1, planning:27, sibling:3, tests:7 |  |
| `emit-probe-matrix-profile.py` | entry | docs:1, make:1, tests:1 |  |
| `emit-qr.sh` | entry | docs:1, make:1, planning:5, tests:2 |  |
| `emit-sbom.py` | entry | make:1, tests:1 |  |
| `emit-singbox.sh` | entry | ansible:2, docs:8, make:1, notes:1, other:contract:1, planning:20, sibling:5, tests:7 |  |
| `encrypted_client_document.py` | library | notes:1, planning:1, sibling:10, tests:11 | `awg_client.py`, `client_payload.py`, `device_lifecycle.py` +7 |
| `field-analytics-block.sh` | entry | docs:1, planning:2, tests:1 |  |
| `field-analytics-evidence.py` | entry | docs:1, planning:3, tests:1 |  |
| `firewall_collector_ingress.py` | entry+library | ansible:1, sibling:1, tests:1 | `validate-ansible-extra-vars.py` |
| `firewall_tailnet_ssh_relay.py` | entry | ansible:2, notes:2, tests:1 |  |
| `fleet-inspect.py` | entry | make:1, notes:3, tests:1 |  |
| `fleet-maintenance.py` | entry | make:1, planning:3, tests:1 |  |
| `fleet-rotate.sh` | entry | docs:2, make:1, notes:1, planning:9, tests:5 |  |
| `fleet-status.sh` | entry | docs:1, make:1, notes:1, planning:2, tests:1 |  |
| `fleet_inspection.py` | library | planning:16, sibling:25, tests:16 | `backup-configure.py`, `bootstrap-tailnet.py`, `ci-real-deploy.py` +22 |
| `fleet_rotation.py` | entry | planning:3, sibling:1, tests:3 |  |
| `fleet_rotation_liveness.py` | library | planning:2, sibling:2, tests:1 | `fleet-maintenance.py`, `fleet_rotation.py` |
| `fleet_status.py` | entry | planning:2, sibling:1, tests:1 |  |
| `healthcheck.sh` | entry | docs:1, tests:1 |  |
| `hoster-avoid-asns.py` | entry+library | sibling:3, tests:3 | `address_admission.py` |
| `hysteria_ech.py` | entry | make:1, tests:5 |  |
| `hysteria_release.py` | entry | docs:1, tests:1 |  |
| `idle-cycle-measure.sh` | entry | docs:4, sibling:1, tests:1 |  |
| `idle-cycle-server-correlate.py` | entry | docs:2, sibling:1 |  |
| `incy_config.py` | entry | make:1, tests:1 |  |
| `inspect-tailnet-bootstrap.py` | entry | make:1 |  |
| `install-liveness-sentinel.sh` | entry | make:1, planning:1, tests:1 |  |
| `install-operator-crons.sh` | entry | docs:1, make:1, notes:1, planning:5, scheduler:1, tests:6 |  |
| `install-real-vps-awg-client-tools.py` | entry, node-copied | ansible:2, docs:1, planning:5, sibling:1, tests:3 |  |
| `install-real-vps-awg-nat-local.sh` | entry | ansible:1, docs:2, tests:2 |  |
| `install-sshd-recovery.py` | entry | make:1, notes:1, planning:2, tests:2 |  |
| `install-vpnd.py` | entry+library | make:1, notes:1, sibling:2, tests:1 | `check-vpnd-package.py` |
| `install-vpnd.sh` | entry | docs:2, planning:1, scheduler:1, skills:1, tests:1 |  |
| `install_liveness_sentinel.py` | entry+library | make:1, notes:2, planning:5, sibling:5, tests:5 | `cloud_promotion_scope.py`, `deploy-controller.py`, `disposable_promotion.py` +1 |
| `issue-bootstrap.sh` | entry | docs:6, make:1, planning:2, sibling:1, tests:3 |  |
| `issue-sub-token.sh` | entry | docs:5, make:1, other:secrets:2, planning:8, sibling:3, skills:1, tests:5 |  |
| `issue_sub_token.py` | entry | planning:7, sibling:2, tests:6 |  |
| `known-good.py` | entry | make:1, planning:2, tests:2 |  |
| `list-container-images.py` | entry | ci:1, tests:3 |  |
| `liveness_generation.py` | entry+library | notes:1, sibling:4, tests:3 | `install_liveness_sentinel.py`, `monitor-protocol-liveness.py`, `protocol-liveness.py` |
| `liveness_profiles.py` | library | notes:2, planning:28, sibling:2, tests:7 | `check-liveness-profile-compatibility.py`, `install_liveness_sentinel.py` |
| `maintenance_catalog.py` | library | sibling:1, tests:1 | `fleet-maintenance.py` |
| `monitor-protocol-liveness.py` | entry | make:1, notes:1, planning:7, tests:2 |  |
| `monitor-reality-target.sh` | entry | make:1, notes:2, planning:3, sibling:1, tests:2 |  |
| `naive-client.py` | entry+library | make:1, notes:1, planning:1, sibling:2, tests:2 | `awg_client.py`, `device_migration_credentials.py` |
| `network-exposure-gate.py` | entry | ansible:1, docs:2, notes:2, sibling:2, tests:3 |  |
| `network-exposure-review-controller.py` | entry | make:1, notes:2, tests:1 |  |
| `new-client.sh` | entry | ansible:1, docs:9, make:1, notes:5, other:secrets:2, planning:14, sibling:4, skills:2, tests:7 |  |
| `new-cohort.sh` | entry | notes:2, planning:3, sibling:1, tests:1 |  |
| `no_listener_promotion.py` | library | planning:3, sibling:2, tests:1 | `deploy-controller.py`, `sshd-baseline-controller.py` |
| `normalize-subscription-expiry.py` | entry+library | sibling:2, tests:1 | `device_lifecycle_io.py` |
| `ntfy-curl-config.sh` | entry | planning:3, sibling:5, tests:3 |  |
| `observability-contract.py` | entry+library | planning:4, sibling:3, tests:2 | `observability-operator.py`, `validate-secrets.py` |
| `observability-operator.py` | entry+library | make:1, notes:3, planning:14, sibling:2, tests:2 | `deployment_silence.py` |
| `observability-staging-acceptance.py` | entry | make:1, notes:1, planning:1, tests:3 |  |
| `observability-staging-cleanup.py` | entry | make:1, notes:1, planning:3, tests:2 |  |
| `operator-context.py` | entry | docs:1, make:1, sibling:1 |  |
| `operator-kit.py` | entry | docs:1, make:1, sibling:2, tests:1 |  |
| `operator-maintenance.py` | entry | make:1, notes:1, planning:2, tests:1 |  |
| `operator-schedule.py` | entry | make:1, tests:1 |  |
| `operator_kit.py` | library | sibling:1, tests:1 | `operator-maintenance.py` |
| `operator_maintenance_io.py` | library | sibling:7, tests:2 | `check-engine-interop.py`, `fleet-maintenance.py`, `maintenance_catalog.py` +4 |
| `operator_private.py` | library | notes:1, planning:2, sibling:3, tests:1 | `operator-maintenance.py`, `operator_kit.py`, `operator_release.py` |
| `operator_release.py` | library | sibling:2, tests:1 | `operator-maintenance.py`, `operator_kit.py` |
| `ops_deploy_inputs.py` | entry+library | docs:2, planning:1, sibling:1, tests:1 | `validate-ops-repo.py` |
| `payload_failover_policy.py` | library | notes:1, planning:1, sibling:3, tests:4 | `check-transport-activation.py`, `client_payload.py`, `validate-bundle.py` |
| `payload_probe_content.py` | entry+library, node-copied | ansible:1, docs:1, notes:3, planning:3, sibling:3, tests:7 | `check-transport-activation.py`, `serve-payload-probe.py` |
| `policy-plan.sh` | entry | make:1, notes:5, planning:6, sibling:1, tests:4 |  |
| `porkbun-import-blocks.py` | entry | docs:1, planning:2, tests:1 |  |
| `pre-commit-placeholder-scan.py` | entry | docs:1, hooks:1, tests:1 |  |
| `prepare-disposable-promotion-intent.py` | entry | make:1, notes:3, planning:4, tests:1 |  |
| `prepare-observability-pki.py` | entry | make:1, notes:1, tests:1 |  |
| `prepare-observability-staging.py` | entry+library | make:1, notes:1, sibling:1, tests:1 | `prepare-observability-pki.py` |
| `prepare-vpnd-mutation-tree.py` | entry | make:1, sibling:1, tests:1 |  |
| `private-operator-lock.py` | entry | notes:1, sibling:4, tests:2 |  |
| `private_client_artifact.py` | library | planning:1, sibling:5, tests:2 | `awg_client.py`, `client_payload.py`, `device_lifecycle_io.py` +2 |
| `probe-asn.sh` | entry | docs:4, make:1, notes:1, planning:5, sibling:4, tests:3 |  |
| `probe-matrix-cell.sh` | entry | make:1 |  |
| `probe-matrix-driver.py` | entry | docs:1, make:1, notes:3, planning:4, sibling:1, tests:2 |  |
| `probe-payload-throttle.sh` | entry | docs:2, make:1, notes:1, planning:1, tests:2 |  |
| `probe-sni-survival.sh` | entry | ansible:1, docs:4, make:1, sibling:1, tests:2 |  |
| `probing-summary-remote.py` | entry | docs:2, notes:2, planning:7, sibling:1, tests:2 |  |
| `probing-summary.sh` | entry | docs:1, make:1, notes:2, planning:4, sibling:1, tests:1 |  |
| `promote-spare.sh` | entry | make:1, tests:3 |  |
| `protocol-liveness.py` | entry+library | docs:1, make:1, notes:1, planning:10, sibling:7, tests:4 | `bundle_health.py`, `fleet_rotation_liveness.py`, `install_liveness_sentinel.py` +1 |
| `provision-disposable-liveness-runtime.py` | entry | ansible:1, docs:1, make:1, notes:2, planning:7, tests:3 |  |
| `public_site.py` | entry | ansible:2, make:1, notes:2, planning:3, tests:4 |  |
| `public_site_inputs.py` | library | planning:1, sibling:4, tests:2 | `deploy-controller.py`, `fleet-maintenance.py`, `public_site.py` +1 |
| `real-vps-awg-nat-echo.py` | entry, node-copied | ansible:1, tests:2 |  |
| `real-vps-awg-nat-rotation.py` | entry | ansible:1, tests:1 |  |
| `real-vps-awg-nat-server.py` | entry, node-copied | ansible:1, tests:1 |  |
| `real-vps-awg-nat.py` | entry | ci:1, docs:1, sibling:2, tests:1 |  |
| `reality-target-monitor-probe.sh` | entry | planning:3, sibling:1, tests:1 |  |
| `reality_target_monitor.py` | entry | planning:3, sibling:2, tests:1 |  |
| `reality_target_validation.py` | entry | notes:2, planning:12, sibling:2, tests:4 |  |
| `recovery.py` | entry+library, node-copied | make:1, planning:2, sibling:2, tests:3 | `recovery_promotion.py` |
| `recovery_guest.py` | entry | sibling:1, tests:1 |  |
| `recovery_io.py` | library | sibling:13, tests:6 | `cloud_promotion_scope.py`, `fleet-maintenance.py`, `maintenance_catalog.py` +10 |
| `recovery_promotion.py` | library | planning:5, sibling:3, tests:2 | `deploy-controller.py`, `sshd-baseline-controller.py`, `sshd-promotion-proof.py` |
| `recovery_provider.py` | entry+library | sibling:3, tests:2 | `recovery_promotion.py`, `recovery_runtime.py` |
| `recovery_runtime.py` | library | planning:2, sibling:1, tests:1 | `recovery.py` |
| `refresh-ip-asn-dataset.sh` | entry | ansible:2, docs:2, notes:2, other:.gitignore:1, planning:2, tests:1 |  |
| `release-inputs.py` | entry | ci:1, make:1, planning:4 |  |
| `render-cloud-init-ci.py` | entry | ci:1, make:1, notes:2, planning:1, tests:3 |  |
| `render-console-bootstrap.py` | entry | make:1, tests:1 |  |
| `render-inventory.sh` | entry | ansible:5, docs:8, make:1, notes:15, planning:14, sibling:2, tests:7 |  |
| `render-snapshots.py` | entry | ci:1, docs:3, hooks:1, make:1, notes:2, planning:4, sibling:1, tests:3 |  |
| `renew-self-steal-cert.py` | entry | make:1, planning:2, tests:1 |  |
| `require-vpn-selection.py` | entry | make:1, notes:1, tests:2 |  |
| `resolve-subscription-port.py` | entry | sibling:2, tests:2, vpnd:1 |  |
| `restore-tf-state.py` | entry | make:1, notes:1, planning:2, sibling:1, tests:1 |  |
| `restore.sh` | entry | docs:1, planning:4, skills:1, tests:3 |  |
| `retire-unbound-staging-client.py` | entry+library | make:1, planning:5, sibling:1, tests:3 | `retire-unbound-staging-executor.py` |
| `retire-unbound-staging-executor.py` | entry | make:1, planning:2, tests:1 |  |
| `ripdpi_cohort_fingerprint.py` | entry+library | docs:1, notes:1, planning:6, sibling:2, tests:6 | `awg_client.py`, `validate-bundle.py` |
| `rotate-cohort-token.sh` | entry | ansible:1, docs:1, other:secrets:2, planning:2, tests:2 |  |
| `rotate-secrets.sh` | entry | docs:3, notes:1, planning:14, sibling:2, tests:3 |  |
| `run-real-vps-awg-nat-local.sh` | entry | other:contract:1, sibling:2, tests:1 |  |
| `scan-reality-targets.sh` | entry | ci:1, docs:3, make:1, planning:3, scheduler:1, sibling:3, tests:2 |  |
| `select-ci-checks.py` | entry | ci:1, docs:1, notes:2, planning:2, tests:1 |  |
| `serve-payload-probe.py` | entry, node-copied | ansible:6, docs:4, notes:4, other:contract:1, other:secrets:1, planning:4, tests:4 |  |
| `setup-yubikey-age.sh` | entry | docs:1, make:1, planning:2, tests:1 |  |
| `setup_yubikey_age.py` | entry | sibling:1, tests:1 |  |
| `snell-refinement.py` | entry | make:1, notes:1, tests:1 |  |
| `spot-check-secrets.py` | entry | docs:1, make:1, planning:3, sibling:3, tests:3 |  |
| `ssh-ownership.py` | entry | make:1, notes:1, planning:2 |  |
| `sshd-baseline-controller.py` | entry | ansible:1, notes:1, planning:6, sibling:1, tests:3 |  |
| `sshd-promotion-proof.py` | entry | docs:2, planning:3, sibling:3, tests:5 |  |
| `sshd_bundle_source.py` | library | notes:1, sibling:5, tests:2 | `bootstrap-tailnet.py`, `deploy-controller.py`, `install-sshd-recovery.py` +2 |
| `sshd_contexts.py` | library, node-copied | ansible:2, notes:1, sibling:8, tests:3 | `bootstrap-tailnet.py`, `ci_deployment.py`, `deploy-controller.py` +5 |
| `sshd_transaction_limits.py` | library | sibling:2, tests:3 | `deploy-controller.py`, `sshd-baseline-controller.py` |
| `staging-cleanup-guard.py` | entry+library | make:1, planning:3, sibling:3, tests:2 | `ci-ssh-seed.py`, `retire-unbound-staging-client.py` |
| `staging-tailnet-recovery.py` | entry | make:1, notes:1, tests:1 |  |
| `staging_lifecycle.py` | entry+library | sibling:7, tests:3 | `ci-ssh-seed.py`, `disposable_liveness_executor.py`, `observability-staging-cleanup.py` +3 |
| `state-lock-probe.sh` | test-only | planning:4, tests:1 |  |
| `sub-reads-filter.py` | entry | sibling:1 |  |
| `sub-reads.sh` | entry | docs:1, make:1, notes:2, sibling:1, tests:1 |  |
| `tailnet-check.py` | entry+library, node-copied | ansible:5, planning:1, sibling:1, tests:2 | `bootstrap-tailnet.py` |
| `tailnet-configure.py` | entry+library, node-copied | ansible:1, planning:1, sibling:1, tests:1 | `bootstrap-tailnet.py` |
| `tailnet-firewall-recover.py` | library, node-copied | ansible:2, sibling:1, tests:1 | `bootstrap-tailnet.py` |
| `tailnet-network-controller.py` | entry | make:1, planning:1, tests:3 |  |
| `tailnet-network-executor.py` | entry+library | sibling:1, tests:2 | `tailnet-network-controller.py` |
| `tailnet-network-guest.py` | entry+library, node-copied | ansible:4, notes:1, sibling:3, tests:1 | `bootstrap-tailnet.py`, `tailnet-network-controller.py`, `tailnet_firewall.py` |
| `tailnet-network-promotion.py` | library | planning:4, sibling:2, tests:2 | `tailnet-network-controller.py`, `tailnet-network-executor.py` |
| `tailnet-recover.py` | entry+library, node-copied | ansible:2, sibling:1, tests:2 | `bootstrap-tailnet.py` |
| `tailnet-validate-sources.py` | entry | ansible:3, tests:3 |  |
| `tailnet_bootstrap_probe.py` | library, node-copied | ansible:1, sibling:2, tests:3 | `bootstrap-tailnet.py`, `tailnet_firewall.py` |
| `tailnet_firewall.py` | library, node-copied | ansible:2, docs:1, planning:3, sibling:4, tests:3 | `ansible/roles/tailnet-management/molecule/default/bootstrap-fixture.py`, `bootstrap-tailnet.py`, `tailnet-configure.py` +2 |
| `tailnet_management.py` | library, node-copied | ansible:2, notes:1, planning:2, sibling:13, tests:6 | `ansible/roles/tailnet-management/molecule/default/bootstrap-fixture.py`, `bootstrap-tailnet.py`, `ci-real-deploy.py` +10 |
| `template_render.py` | library | docs:1, notes:1, planning:2, sibling:5, tests:66 | `check-templates-render.py`, `check-xray-breaking-changes.py`, `observability-operator.py` +2 |
| `terraform-env.sh` | entry | docs:12, make:1, notes:11, other:templates:1, planning:17, sibling:30, terraform:6, tests:25, vpnd:1 |  |
| `terraform-plan-policy.py` | entry | notes:2, planning:1, sibling:1, tests:2 |  |
| `test-awg-source-candidate.py` | entry | make:1, planning:2, tests:1 |  |
| `test-tls-policing.sh` | entry | docs:2, make:1, notes:1 |  |
| `test-vpnd-mutants.sh` | entry | ci:1, make:1, notes:2, tests:1 |  |
| `tf-policy-test.sh` | entry | make:1, notes:2, planning:3, tests:2 |  |
| `tofu_backend.py` | entry+library | notes:2, sibling:5, tests:9 | `restore-tf-state.py`, `tailnet-network-promotion.py`, `validate-ops-repo.py` |
| `tofu_state.py` | library | notes:2, planning:5, sibling:13, tests:6 | `bootstrap-tailnet.py`, `ci-real-deploy.py`, `ci-ssh-seed.py` +10 |
| `tofu_tfvars.py` | entry+library | docs:1, make:1, notes:2, sibling:8, tests:6 | `observability-staging-cleanup.py`, `recovery_runtime.py`, `tailnet-network-promotion.py` |
| `transport-reachability-matrix.sh` | entry | docs:2, sibling:1, tests:1 |  |
| `transport_destination_policy.py` | entry+library, node-copied | ansible:8, notes:2, planning:16, sibling:9, tests:8 | `cascade-classifier-proxy.py`, `firewall_tailnet_ssh_relay.py`, `template_render.py` +5 |
| `transport_egress_config.py` | entry+library | ansible:3, notes:1, planning:4, sibling:1, tests:8 | `template_render.py` |
| `transport_egress_host_context.py` | entry, node-copied | ansible:1, notes:1, tests:1 |  |
| `transport_egress_kernel.py` | entry+library, node-copied | ansible:2, notes:1, planning:7, sibling:1, tests:5 | `transport_egress_config.py` |
| `transport_egress_normalizer.py` | entry+library, node-copied | ansible:5, planning:11, sibling:1, tests:8 | `transport_egress_config.py` |
| `transport_private_authority.py` | library, node-copied | ansible:4, notes:1, planning:1, sibling:2, tests:3 | `cascade-classifier-proxy.py`, `transport_egress_normalizer.py` |
| `transport_semantics.py` | entry+library, node-copied | ansible:12, docs:3, notes:7, other:secrets:1, planning:17, sibling:15, tests:34 | `ansible/roles/runtime-release/files/transport_runtime_probe.py`, `ansible/roles/runtime-release/files/transport_runtime_validate.py`, `ansible/roles/runtime-release/files/validate_yaml_mapping.py` +14 |
| `transport_socks.py` | library, node-copied | ansible:4, planning:1, sibling:1, tests:7 | `ansible/roles/transport-egress/files/generation.py`, `transport_egress_normalizer.py` |
| `validate-ansible-extra-vars.py` | entry+library | docs:2, make:1, notes:2, planning:10, sibling:4, tests:6 | `device_lifecycle_io.py`, `ops_deploy_inputs.py` |
| `validate-bundle.py` | entry | ci:1, docs:2, make:1, notes:2, planning:16, sibling:1, tests:7 |  |
| `validate-field-report.py` | entry+library, node-copied | ansible:1, docs:2, notes:3, other:contract:1, planning:2, sibling:1, tests:2 | `validate-bundle.py` |
| `validate-ops-environments.py` | entry | docs:2, other:templates:1, planning:8, tests:1 |  |
| `validate-ops-repo.py` | entry | docs:3, other:templates:1, planning:9, tests:2 |  |
| `validate-ops-request.py` | entry | docs:1, other:templates:1, planning:4, sibling:1, tests:2 |  |
| `validate-reality-target.sh` | entry | ansible:1, docs:5, make:1, other:secrets:1, planning:3, sibling:3, tests:2 |  |
| `validate-secrets.py` | entry+library | ci:1, docs:1, hooks:1, make:1, notes:1, other:requirements.in:1, planning:40, sibling:7, skills:1, tests:11 | `observability-operator.py` |
| `validate-vpnd-release-tag.sh` | entry | ci:2, tests:3 |  |
| `verify-public-listeners.py` | entry | ansible:1, planning:4, tests:1 |  |
| `verify-ssh-listeners.py` | entry | ansible:1, tests:1 |  |
| `vpn-protocol-liveness.py` | entry+library | ansible:2, notes:3, planning:10, sibling:1, tests:5 | `install_liveness_sentinel.py` |
| `vpnd-cli.py` | entry | docs:1, hooks:1, make:1, notes:2, planning:2, tests:3 |  |
| `vpnd-sbom.py` | entry | ci:1, make:1, tests:1 |  |
| `vultr-staging-cleanup-guard.py` | entry | make:1, planning:2, sibling:2, tests:2 |  |
| `wait-cloud-init.sh` | entry | make:1, notes:2, planning:4, tests:1 |  |
| `wait-public-tls-dns.py` | entry | ansible:1, tests:2 |  |
| `warm-spare-watcher.sh` | entry | make:1, planning:2, scheduler:1, tests:2 |  |
| `workspace-status.py` | entry | make:1, notes:2, planning:1, tests:1 |  |

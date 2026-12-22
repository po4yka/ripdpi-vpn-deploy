# Source of truth

> **Status:** Current · **Type:** reference · **Tier:** CORE · **Reviewed:** 2026-12-08

Each artifact has one canonical location. Change it there first, then update the consumers in the same change.

For monitoring changes or historical `MON-`/fleet-observation task lookups, start at [the current contract and task history](observability-operations.md#current-contract-and-task-history).

| Artifact | Canonical location | Must stay in sync with |
|---|---|---|
| CLI flags / subcommands | `vpnd/src/vpnd/cli.py` | README, runbooks |
| vpnd version | `vpnd/pyproject.toml` `[project].version`, edited by hand | `vpnd --version`, host registry `deployed_with` |
| Secrets schema (structure) | `secrets/schema.json` + `scripts/validate-secrets.py` | `ansible/roles/*/`, `vpnd.secrets` |
| Secrets schema (coverage) | `scripts/check-secrets-coverage.py` | `secrets/prod.secrets.example.yaml`, all Jinja2 templates |
| RIPDPI bundle contract (v3) | `contract/ripdpi-bundle.schema.json` (+ `scripts/validate-bundle.py`, [ripdpi-bundle](ripdpi-bundle.md)) | `scripts/emit-bundle.sh`, `scripts/client_payload.py`, vendored copy in the RIPDPI client repo |
| Client field-report contract (v2) | `contract/client-field-report.schema.json` (+ `scripts/validate-field-report.py`) | `contract/negative/report-*.json`, vendored copy in the RIPDPI client repo |
| Client network-hint contract (v1) | `contract/client-network-hint.schema.json` | `contract/negative/hint-*.json`, `ansible/roles/subscription-host/files/vpn-field-report.py`, vendored copy in the RIPDPI client repo |
| Node address check contract (v2) | `contract/node-address-check.schema.json` + `contract/node-address-check.golden.json` | `scripts/address_admission.py`, vendored copy in the RIPDPI client repo |
| AWG cohort fingerprint algorithm | `scripts/ripdpi_cohort_fingerprint.py` + `contract/cohort-fingerprint.golden.json` | `scripts/emit-bundle.sh`, client `AmneziaWgParameters.cohortFingerprint()` |
| AWG arm64 S3/S4 version floor | `contract/amneziawg-arm64-version-floor.json` | role/schema guard, client vendored policy |
| Protocol toggles | names: `toggle_role_map` in `ansible/role-tiers.yml`; values: the complete `vpn` map of the profile in `ansible/group_vars/vpn-*.yml`, or of `ansible/group_vars/all.yml` for a host without a profile | `ansible/roles/*/`, vpnd config templates |
| Recipient page | `vpnd/templates/recipient.html` | `ansible/roles/subscription-host/`, `docs/demo/` |
| AWG cohort profiles | `ansible/roles/amneziawg/vars/cohorts/` | [awg-cohorts](awg-cohorts.md) |
| Xray version pin | SOPS secret `xray.version` (see `secrets/prod.secrets.example.yaml`) | `ansible/roles/xray/defaults/main.yml` (sentinel only), [xray-release-line](xray-release-line.md) |

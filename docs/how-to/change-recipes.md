# Add a role, provider, vpnd command or AmneziaWG cohort

> **Status:** Current · **Type:** how-to · **Tier:** TACTICAL · **Reviewed:** 2026-12-08

Each recipe lists every place that must change together. The checks named in each step fail when a step is missing.

## New Ansible role

1. Scaffold `ansible/roles/<name>/` (tasks, defaults, meta and handlers as needed).
2. Add its `vpn.enable_<name>` toggle to `ansible/group_vars/all.yml`, every profile, the `vpn` map of each non-VPN playbook and `ansible/molecule/vars/vpn-toggles.yml`. Read the toggle without `default(...)`.
3. Classify it in `ansible/role-tiers.yml` (tier and `toggle_role_map`). `scripts/check-deploy-profile.py` checks this.
4. Add any secret keys to `secrets/prod.secrets.example.yaml` and `secrets/schema.json`. The coverage validator fails a PR that misses this.
5. Add a Molecule scenario and its CI matrix entry, or a justified skip in [the testing reference](../reference/testing.md).
6. Create goldens for new templates with `make snapshot-update`.
7. Include the role in `ansible/playbooks/site.yml` behind the toggle.
8. Update `README.md` if operator-facing behaviour changed.

## New Terraform provider

1. Create `terraform/providers/<name>/` that exports the same outputs as the other roots, so `scripts/render-inventory.sh` keeps its generic path. Add provider code there only for incompatible keys or a guest-convergence check.
2. Validate constrained inputs with `contains([...])` allowlists like the existing roots, and add `mock_provider` cases under `tests/` for `make tf-test`.
3. Keep DNS inside the owning root behind an explicit opt-in variable (`terraform/providers/vultr/dns.tf`). Roots never compose each other as modules.
4. Add the name to every hardcoded provider list: Makefile loops, the `ci.yml` provider matrices, `scripts/terraform-env.sh`, `scripts/backup-tf-state.sh`, `scripts/tf-policy-test.sh`, `scripts/destroy.sh`, the liveness allowlists (`contract/protocol-liveness.schema.json`, `scripts/liveness_profiles.py`, `scripts/install_liveness_sentinel.py`), `vpnd/src/vpnd/config.py`, and the provider tuples in `tests/unit/` (for example `test_provider_listeners_parity.py`).
5. This list drifts. Finish with `rg -il scaleway --hidden -g '!terraform/providers/**'` and cover every enumeration it finds.
6. Add a row to [the provider notes](../reference/provider-notes.md).

## New vpnd command

1. Add the command to `vpnd/src/vpnd/cli.py`. It owns the parser, global-flag precedence, help, completions and the man pages.
2. Add an async `run(ctx, args)` handler under `vpnd/src/vpnd/commands/`. Dispatch is in `vpnd/src/vpnd/__main__.py`.
3. Test the actual parser behaviour, then run `make docs-reference` to refresh [the command reference](../reference/vpnd-commands.md).

## New AmneziaWG cohort

1. Add `ansible/roles/amneziawg/vars/cohorts/<technical-slug>.yml` with the obfuscation parameters. Name the slug after the packet shape (for example `narrow-junk-sequential`), never after the carrier, ISP or region where it was measured.
2. Add its row to [the cohort reference](../reference/awg-cohorts.md): junk sizes, init and response sizes, and the H1..H4 strategy.

## Context

See `proposal.md`. The pinned providers decide replacement, not this repository: hcloud 1.70.2 marks `hcloud_ssh_key.public_key` RequiresReplace with no diff suppression, and upcloud 5.49.1 marks the `upcloud_server.login` block RequiresReplace. Every existing Hetzner and UpCloud node has the creation-time key text, comment included, in state, and every server has `prevent_destroy`.

## Goals / Non-Goals

- Goal: a comment-only or trailing-whitespace edit of the first key plans no change on Hetzner and UpCloud.
- Goal: a change of the administrator name or of the key algorithm or body still fails the plan.
- Goal: the first plan after this change is a no-op for every existing environment, without an operator step.
- Non-goal: change Vultr or Scaleway, the shared cloud-init template, or the recovery checker `scripts/check-bootstrap-guard-plan.py` (its exact Hetzner key comparison for a restored backup stays stricter than the root).
- Non-goal: a shared Terraform module for the four roots.

## Decisions

- Keep the stored provider value with `ignore_changes` and check identity with a postcondition: Hetzner on `hcloud_ssh_key.admin`, UpCloud on `upcloud_server.vpn`. The planned value then equals the prior state, so the provider's RequiresReplace has nothing to act on, and the postcondition compares `regex("^[^ ]+ [^ ]+", trimspace(...))` of the stored text with the same form of the requested first key. Vultr already uses this pattern for `os_id`.
- Rejected: send the normalized key (`local.bootstrap_key`) to the provider. Every node whose stored key has a comment would plan a key or server replacement.
- Rejected: a new `terraform_data` digest listed in `replace_triggered_by`, as on Vultr and Scaleway. On OpenTofu 1.13.10 the creation of a referenced resource triggers the replacement of the existing server (offline check with the built-in provider; also recorded in `docs/how-to/incident.md`), so every environment would need a targeted apply first.
- Remove `hcloud_ssh_key.admin.public_key` from the Hetzner server triggers: with `ignore_changes` it can no longer change, and the key name, `terraform_data.admin_user` and `terraform_data.ssh_port` triggers stay. An explicit replacement of the key resource (`-replace`, or a key deleted outside OpenTofu) still replaces the server: `hcloud_server.ssh_keys` is ForceNew in hcloud 1.70.2, so the new key ID refuses the plan at `prevent_destroy`.

## Contracts and ownership

- Terraform roots `terraform/providers/hetzner` and `terraform/providers/upcloud`; their mock tests; the native lifecycle test `tests/unit/test_provider_bootstrap_lifecycle.py`.
- Spec `security/ci-operator-identities` REQ-CIID-SEPARATE.
- Cloud-init still receives the full key list, and `baseline` converges `authorized_keys` from it; neither changes.

## Risks / Trade-offs

- A real identity edit fails at a postcondition instead of `prevent_destroy` → the error message names the replacement-node path, and the native test asserts the new diagnostic.
- `ignore_changes` hides later edits of the ignored attributes → only identity lives there, and the postcondition checks it on every plan. UpCloud `create_password` sits in the same block and stays `false`.
- Mock providers do not apply provider plan modifiers → the no-op rests on `ignore_changes` keeping the prior value, which the mock apply-then-plan runs and the native test show, plus the provider source facts above. A real plan is not part of this change.

## Migration Plan

Forward: none; the next ordinary plan of an existing environment shows no change. A new environment registers the key text as given. Rollback: revert the commit; the restored configuration again compares the exact text, so an environment whose tfvars comment changed in the meantime must restore that text before it can plan. No rollout gate beyond the normal reviewed plan.

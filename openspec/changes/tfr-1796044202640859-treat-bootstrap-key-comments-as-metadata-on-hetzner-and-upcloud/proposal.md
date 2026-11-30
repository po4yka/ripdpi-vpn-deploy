# Change: Treat bootstrap key comments as metadata on Hetzner and UpCloud

Task ID: `TFR-1796044202640859`

## Why

Vultr and Scaleway identify a node by the algorithm and body of the first administrative SSH key; its comment is metadata. Hetzner and UpCloud still use the exact text. On Hetzner, `hcloud_ssh_key.public_key` is RequiresReplace in the pinned provider and the server lists it in `replace_triggered_by`. On UpCloud, the whole `login` block is RequiresReplace. So an edit of only the comment, or a trailing newline from `file()`, makes the next ordinary plan propose a server replacement, which `prevent_destroy` refuses. The operator then cannot plan any other change until the tfvars text matches the creation-time text again. The audit of the four provider roots found this drift.

## What Changes

- Hetzner keeps the registered `public_key` text (`ignore_changes`) and refuses a different key algorithm or body with a postcondition on the key resource. The server no longer triggers on the key text; it still triggers on the key name, the username and the SSH port.
- UpCloud keeps the stored `login` block (`ignore_changes`) and refuses a different `admin_user` or key algorithm or body with a postcondition on the server.
- A real identity change still fails the plan, now at the postcondition instead of at `prevent_destroy`. The operator path stays the same: provision a replacement node.
- Existing environments plan no change. No state migration, targeted apply or new resource is needed.

## Capabilities

### New Capabilities

- None.

### Modified Capabilities

- `security/ci-operator-identities`: the "Edit bootstrap key metadata" scenario of REQ-CIID-SEPARATE covers all four provider roots instead of Vultr and Scaleway only.

## Impact

- Terraform: `terraform/providers/hetzner/main.tf`, `terraform/providers/upcloud/main.tf` and their `tests/lifecycle.tftest.hcl`.
- Tests: `tests/unit/test_provider_bootstrap_lifecycle.py` (Hetzner comment and newline edits become no-op; a Hetzner key-body edit fails at the key postcondition).
- Notes: `terraform/CLAUDE.md`, `terraform/providers/hetzner/CLAUDE.md`, `terraform/providers/upcloud/CLAUDE.md`.
- No Ansible, cloud-init, secrets, vpnd or client change. No live action.

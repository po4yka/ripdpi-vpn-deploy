# Native Terraform tests

These `*.tftest.hcl` files exercise the module without contacting UpCloud. `mock_provider "upcloud" {}` short-circuits every API call, so the assertions evaluate against the plan graph alone.

## Run

```bash
make tf-test
# or:
(
  export TF_VAR_state_passphrase=tf-test-passphrase-not-a-secret TF_VAR_plan_backend_scope=offline-test
  cd terraform/providers/upcloud && tofu init -backend=false && tofu test
)
```

Requires the exact OpenTofu version that `versions.tf` and `mise.toml` pin; another version is refused.

## What this covers

`firewall.tftest.hcl` — for every variable combination that affects the rule set, the resulting `firewall_rule` block list must include the expected ports and omit the forbidden ones. Catches:

  * REALITY TCP/443 dropped on a refactor
  * UDP/443 leaking when `enable_hysteria = false`
  * SSH accepting `0.0.0.0/0` (fail-closed contract)
  * XHTTP port duplication when it collides with REALITY:443
  * Default-deny rule dropped (silent accept-any regression)
  * `nginx_xhttp_public_port` validation rejecting out-of-range values

`server.tftest.hcl` — cloud-init enablement, single public NIC by default, secondary public NIC only when `additional_public_ip = true`, `storage_template` must be UUID-shaped. The file also covers Starter plan storage, observer and split-hop egress node limits, IPv6, movable service addresses and the server identity output.

`admin-keys.tftest.hcl`, `lifecycle.tftest.hcl`, `management.tftest.hcl`, `port-validation.tftest.hcl` and `ssh-seed.tftest.hcl` cover the SSH key list, changes that would replace the node, SSH source and port overlaps, input validation and the CI SSH seed disk.

## What this does NOT cover

  * Whether UpCloud accepts the rule set (API contract drift)
  * Real cloud-init behaviour on the image
  * Apply-time provider quirks

Those live in the `real-vps-deploy` workflow.

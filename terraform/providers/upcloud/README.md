# UpCloud provider

Terraform root for a single UpCloud VPS running the provider-neutral Ansible stack.

Credentials come from the ambient `UPCLOUD_TOKEN` or one complete `UPCLOUD_USERNAME`/`UPCLOUD_PASSWORD` pair; never place credentials in tfvars. Use a narrowly scoped token for operator staging. The root exports the same inventory-facing outputs as `providers/hetzner/` and `providers/vultr/`:

- `server_ipv4`
- `server_ipv6`
- `honeypot_ipv4`
- `admin_user`
- `ssh_port`
- `server_hostname`
- `zone`
- `public_listeners`
- `nat_source_port_range` (empty unless UpCloud stateless filtering needs source-port remapping)
- `server_instance_sha256`
- `service_ipv4`
- `service_ipv4_addresses`


Small Starter plans use their exact bundled Standard disk size (10, 20 or 30 GB). The root selects the Standard tier explicitly, so the provider cannot add a MaxIOPS surcharge. A management-only observer sets `node_purpose = "observer"`, `public_listeners = []`, `use_legacy_public_listeners = false` and `enable_hysteria = false`; it is not a VPN fleet node.

Example:

```bash
cp terraform/providers/upcloud/environments/prod.tfvars.example \
   terraform/providers/upcloud/environments/prod.tfvars
$EDITOR terraform/providers/upcloud/environments/prod.tfvars
UPCLOUD_TOKEN=... make PROVIDER=upcloud ENV=prod init plan
```

## Stateless provider-firewall promotion

The UpCloud Public & Utility firewall does not track connections. A fresh node therefore uses `enable_provider_firewall = false` while Terraform still manages the complete future ruleset. After cloud-init and Ansible have installed the guest stateful firewall, verify strict SSH, DNS, outbound TCP/UDP and the public listeners, then set `enable_provider_firewall = true`. The promotion plan must be an in-place update of the same server; any replacement is a stop condition. Promote before the next Terraform change: the plan policy refuses a plan that changes resources while the existing server keeps the firewall off. It allows the first creation, a plan that still creates the firewall rules after an interrupted first apply, and a plan with no resource change.

Return packets are accepted only into `provider_return_ephemeral_ports` (default `32768..60999`) for TCP and UDP over both address families, plus exact DHCP client ports. The provider range is not a stateful allowlist. The `nat_source_port_range` output passes the enabled range through generated inventory. AWG and split-hop egress translate forwarded TCP/UDP source ports into it; retain this inventory authority when deploying those roles. Existing inventories must be regenerated after provider promotion. The applied output is required even when it is empty. For an older state, refresh outputs through the reviewed Terraform workflow before inventory regeneration. Changing tfvars alone does not change the applied NAT authority. Guest nftables remains the enforcement layer for unsolicited packets. Outbound provider traffic is explicitly accepted; guest nftables continues to own egress policy.

<!-- BEGIN_TF_DOCS -->
## Requirements

| Name | Version |
| ---- | ------- |
| <a name="requirement_terraform"></a> [terraform](#requirement\_terraform) | 1.13.10 |
| <a name="requirement_upcloud"></a> [upcloud](#requirement\_upcloud) | ~> 5.48 |

## Modules

No modules.

## Resources

| Name | Type |
| ---- | ---- |
| [terraform_data.ssh_port](https://registry.terraform.io/providers/hashicorp/terraform/latest/docs/resources/data) | resource |
| [upcloud_firewall_rules.vpn](https://registry.terraform.io/providers/UpCloudLtd/upcloud/latest/docs/resources/firewall_rules) | resource |
| [upcloud_floating_ip_address.service_ipv4](https://registry.terraform.io/providers/UpCloudLtd/upcloud/latest/docs/resources/floating_ip_address) | resource |
| [upcloud_server.vpn](https://registry.terraform.io/providers/UpCloudLtd/upcloud/latest/docs/resources/server) | resource |
| [upcloud_storage.ci_ssh_seed](https://registry.terraform.io/providers/UpCloudLtd/upcloud/latest/docs/resources/storage) | resource |
| [upcloud_storage.observer_backup](https://registry.terraform.io/providers/UpCloudLtd/upcloud/latest/docs/resources/storage) | resource |

## Inputs

| Name | Description | Type | Default | Required |
| ---- | ----------- | ---- | ------- | :------: |
| <a name="input_additional_public_ip"></a> [additional\_public\_ip](#input\_additional\_public\_ip) | Allocate a second public IPv4 to this server. Used by the honeypot<br/>role (vpn.enable\_honeypot) so the canary listener can bind to an IP<br/>that has no other service on it, separating its probe traffic from<br/>the real REALITY listener at the IP-reputation level. Off by default. | `bool` | `false` | no |
| <a name="input_admin_ssh_public_keys"></a> [admin\_ssh\_public\_keys](#input\_admin\_ssh\_public\_keys) | Public SSH keys only; the matching private keys stay outside this repo. cloud-init and baseline write all of them to the admin account. The first entry is the operator key and the only one registered with the provider: a different key type or body needs a new node and fails the plan, a comment edit changes nothing, while adding, removing or reordering later entries does not. | `list(string)` | n/a | yes |
| <a name="input_admin_user"></a> [admin\_user](#input\_admin\_user) | Non-root user created by cloud-init for SSH and Ansible access. | `string` | `"deploy"` | no |
| <a name="input_allowed_ssh_cidrs"></a> [allowed\_ssh\_cidrs](#input\_allowed\_ssh\_cidrs) | Source CIDRs allowed to reach ssh\_port/tcp. | `list(string)` | n/a | yes |
| <a name="input_build_env"></a> [build\_env](#input\_build\_env) | Free-form label baked into /etc/vpn-build-id by cloud-init. | `string` | `"prod"` | no |
| <a name="input_ci_ssh_seed"></a> [ci\_ssh\_seed](#input\_ci\_ssh\_seed) | n/a | <pre>object({<br/>    image_path             = string<br/>    image_sha256           = string<br/>    filesystem_uuid        = string<br/>    host_public_key_sha256 = string<br/>  })</pre> | `null` | no |
| <a name="input_enable_backups"></a> [enable\_backups](#input\_enable\_backups) | Enable provider-side server backups (daily, 7-day retention). Off by default: provider images are unencrypted copies of runtime secrets and bypass the restic+age backup role. | `bool` | `false` | no |
| <a name="input_enable_hysteria"></a> [enable\_hysteria](#input\_enable\_hysteria) | Include the Hysteria2 UDP/443 listener in the legacy default set. Explicit public\_listeners ignore this toggle; add hysteria there directly. | `bool` | `true` | no |
| <a name="input_enable_ipv6"></a> [enable\_ipv6](#input\_enable\_ipv6) | Allocate and expose a public IPv6 address. | `bool` | `true` | no |
| <a name="input_enable_provider_firewall"></a> [enable\_provider\_firewall](#input\_enable\_provider\_firewall) | Activate the UpCloud stateless Public & Utility firewall after the exact node has passed guest-firewall and strict-SSH verification. | `bool` | `false` | no |
| <a name="input_labels"></a> [labels](#input\_labels) | Provider-specific resource tags/labels. | `map(string)` | `{}` | no |
| <a name="input_nginx_xhttp_public_port"></a> [nginx\_xhttp\_public\_port](#input\_nginx\_xhttp\_public\_port) | Public TCP port for nginx-xhttp. Keep this in sync with Ansible nginx\_xhttp\_public\_port. | `number` | `8443` | no |
| <a name="input_node_purpose"></a> [node\_purpose](#input\_node\_purpose) | VPN node, management-only independent observer, or split-hop egress Node B; observer and split-hop-egress nodes must declare no public protocol listeners. | `string` | `"vpn"` | no |
| <a name="input_observer_backup_size_gb"></a> [observer\_backup\_size\_gb](#input\_observer\_backup\_size\_gb) | Explicit separate Archive backup disk for the observer; zero creates no extra storage. | `number` | `0` | no |
| <a name="input_plan"></a> [plan](#input\_plan) | Exact UpCloud plan slug, e.g. STARTER-2xCPU-4GB or an existing supported legacy SKU. | `string` | n/a | yes |
| <a name="input_plan_backend_scope"></a> [plan\_backend\_scope](#input\_plan\_backend\_scope) | Provider, workspace and backend configuration digest supplied by the OpenTofu wrapper. | `string` | n/a | yes |
| <a name="input_provider_return_ephemeral_ports"></a> [provider\_return\_ephemeral\_ports](#input\_provider\_return\_ephemeral\_ports) | Linux client ephemeral port range accepted for inbound TCP/UDP return traffic by the stateless provider firewall. | <pre>object({<br/>    start = number<br/>    end   = number<br/>  })</pre> | <pre>{<br/>  "end": 60999,<br/>  "start": 32768<br/>}</pre> | no |
| <a name="input_public_listeners"></a> [public\_listeners](#input\_public\_listeners) | Public TCP/UDP listeners allowed at the provider edge. Specify exactly one of port or port\_range for each entry. Optional family (ipv4, ipv6 or dual; absent means dual) limits the entry to one address family at every layer. | <pre>list(object({<br/>    name       = string<br/>    protocol   = string<br/>    port       = optional(number)<br/>    port_range = optional(string)<br/>    family     = optional(string)<br/>  }))</pre> | `[]` | no |
| <a name="input_server_name"></a> [server\_name](#input\_server\_name) | Hostname / Terraform name of the VPS. | `string` | n/a | yes |
| <a name="input_service_ipv4_generations"></a> [service\_ipv4\_generations](#input\_service\_ipv4\_generations) | Ordered names of movable public IPv4 addresses (floating IPs on the primary public interface) that carry client traffic on this server. The last name is the client endpoint; an earlier name stays attached while devices move to the new address. Empty keeps the primary IPv4 as the client endpoint. | `list(string)` | `[]` | no |
| <a name="input_ssh_port"></a> [ssh\_port](#input\_ssh\_port) | Effective SSH listener port configured by cloud-init and opened at the provider edge. | `number` | `22` | no |
| <a name="input_state_passphrase"></a> [state\_passphrase](#input\_state\_passphrase) | State and plan encryption passphrase, from TF\_VAR\_state\_passphrase only. | `string` | n/a | yes |
| <a name="input_storage_size_gb"></a> [storage\_size\_gb](#input\_storage\_size\_gb) | Root disk size in GB. | `number` | `25` | no |
| <a name="input_storage_template"></a> [storage\_template](#input\_storage\_template) | Storage template UUID to clone from. Pin to a specific Debian 13 / Ubuntu 24.04 template. | `string` | n/a | yes |
| <a name="input_use_legacy_public_listeners"></a> [use\_legacy\_public\_listeners](#input\_use\_legacy\_public\_listeners) | Opt-in to the historical implicit listener set when public\_listeners is empty. New environments must define public\_listeners explicitly; an empty effective contract fails the plan. | `bool` | `false` | no |
| <a name="input_zone"></a> [zone](#input\_zone) | UpCloud zone. Allowed: fi-hel1 (Helsinki), de-fra1 (Frankfurt), nl-ams1 (Amsterdam), sg-sin1 (Singapore). | `string` | n/a | yes |

## Outputs

| Name | Description |
| ---- | ----------- |
| <a name="output_admin_user"></a> [admin\_user](#output\_admin\_user) | n/a |
| <a name="output_honeypot_ipv4"></a> [honeypot\_ipv4](#output\_honeypot\_ipv4) | Secondary public IPv4 used by the honeypot when additional\_public\_ip = true. Null when not allocated. |
| <a name="output_nat_source_port_range"></a> [nat\_source\_port\_range](#output\_nat\_source\_port\_range) | Required forwarded TCP/UDP source-port translation range while the stateless provider firewall is enabled. |
| <a name="output_public_listeners"></a> [public\_listeners](#output\_public\_listeners) | Canonical public listener contract enforced by the provider firewall. |
| <a name="output_server_hostname"></a> [server\_hostname](#output\_server\_hostname) | n/a |
| <a name="output_server_instance_sha256"></a> [server\_instance\_sha256](#output\_server\_instance\_sha256) | Identity of this server generation for per-node verification. |
| <a name="output_server_ipv4"></a> [server\_ipv4](#output\_server\_ipv4) | Public IPv4 address (primary). |
| <a name="output_server_ipv6"></a> [server\_ipv6](#output\_server\_ipv6) | Public IPv6 address (may be null if disabled). |
| <a name="output_service_ipv4"></a> [service\_ipv4](#output\_service\_ipv4) | Client endpoint IPv4: the newest service address, or the primary IPv4 when none is attached. |
| <a name="output_service_ipv4_addresses"></a> [service\_ipv4\_addresses](#output\_service\_ipv4\_addresses) | Movable client-traffic IPv4 addresses attached to the server, in generation order. Empty when the primary IPv4 carries client traffic. |
| <a name="output_ssh_port"></a> [ssh\_port](#output\_ssh\_port) | Effective SSH listener port. |
| <a name="output_zone"></a> [zone](#output\_zone) | Provider-specific zone/region/location identifier. |
<!-- END_TF_DOCS -->

An observer sets `node_purpose = "observer"` and `observer_backup_size_gb = 10`. This adds one encrypted Archive volume for separate backup filesystem admission. VPN nodes keep `observer_backup_size_gb = 0`.

A split-hop egress Node B sets `node_purpose = "split-hop-egress"`, `public_listeners = []` and `enable_hysteria = false`. It publishes no protocol listener and owns no observer storage; the root refuses any public listener for it ([split-hop pilot](../../../docs/how-to/split-hop-pilot.md#2-configure-node-b-egress)).

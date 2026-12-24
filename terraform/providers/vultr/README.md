# Vultr provider

Terraform root for a single Vultr VPS running the provider-neutral Ansible stack.

Credentials come from the `VULTR_API_KEY` environment variable; the provider block stays empty, matching the other provider roots. Never write tokens into tfvars or the provider config.

When API access is restricted by an allowlist, add only the current operator egress address as an exact IP/CIDR before planning; do not admit all IPv4 or IPv6 ranges. The canonical `scripts/terraform-env.sh` wrapper performs a redacted authenticated preflight before Vultr plan/apply/import/refresh operations and distinguishes an ACL rejection from invalid credentials or network failure. After a key replacement, run a scoped `make PROVIDER=vultr ENV=<environment> plan` before revoking the prior key. Never pass a key on the command line or commit it to this repository.

The root exports the same inventory-facing outputs as `providers/upcloud/`:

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

Example:

```bash
cp terraform/providers/vultr/environments/prod.tfvars.example \
   terraform/providers/vultr/environments/prod.tfvars
$EDITOR terraform/providers/vultr/environments/prod.tfvars
VULTR_API_KEY=... make PROVIDER=vultr ENV=prod init plan
```

Before adopting DNS records, follow the [existing DNS state migration](../../../docs/reference/provider-notes.md#migrate-existing-vultr-dns-state). Move a retained legacy binding to the selected `managed` map key instead of importing the same remote record twice. Review a plan with no DNS changes for adoption before applying endpoint updates.

<!-- BEGIN_TF_DOCS -->
## Requirements

| Name | Version |
| ---- | ------- |
| <a name="requirement_terraform"></a> [terraform](#requirement\_terraform) | 1.13.10 |
| <a name="requirement_vultr"></a> [vultr](#requirement\_vultr) | ~> 2.31 |

## Modules

No modules.

## Resources

| Name | Type |
| ---- | ---- |
| [terraform_data.admin_ssh_public_key](https://registry.terraform.io/providers/hashicorp/terraform/latest/docs/resources/data) | resource |
| [terraform_data.admin_user](https://registry.terraform.io/providers/hashicorp/terraform/latest/docs/resources/data) | resource |
| [terraform_data.ssh_port](https://registry.terraform.io/providers/hashicorp/terraform/latest/docs/resources/data) | resource |
| [vultr_dns_record.managed](https://registry.terraform.io/providers/vultr/vultr/latest/docs/resources/dns_record) | resource |
| [vultr_firewall_group.vpn](https://registry.terraform.io/providers/vultr/vultr/latest/docs/resources/firewall_group) | resource |
| [vultr_firewall_rule.icmp](https://registry.terraform.io/providers/vultr/vultr/latest/docs/resources/firewall_rule) | resource |
| [vultr_firewall_rule.ssh](https://registry.terraform.io/providers/vultr/vultr/latest/docs/resources/firewall_rule) | resource |
| [vultr_firewall_rule.tcp_public](https://registry.terraform.io/providers/vultr/vultr/latest/docs/resources/firewall_rule) | resource |
| [vultr_instance.vpn](https://registry.terraform.io/providers/vultr/vultr/latest/docs/resources/instance) | resource |
| [vultr_instance_ipv4.honeypot](https://registry.terraform.io/providers/vultr/vultr/latest/docs/resources/instance_ipv4) | resource |
| [vultr_reserved_ip.service_ipv4](https://registry.terraform.io/providers/vultr/vultr/latest/docs/resources/reserved_ip) | resource |
| [vultr_ssh_key.admin](https://registry.terraform.io/providers/vultr/vultr/latest/docs/resources/ssh_key) | resource |

## Inputs

| Name | Description | Type | Default | Required |
| ---- | ----------- | ---- | ------- | :------: |
| <a name="input_additional_public_ip"></a> [additional\_public\_ip](#input\_additional\_public\_ip) | Allocate a second public IPv4 to this server. Used by the honeypot<br/>role (vpn.enable\_honeypot) so the canary listener can bind to an IP<br/>that has no other service on it, separating its probe traffic from<br/>the real REALITY listener at the IP-reputation level. Off by default. | `bool` | `false` | no |
| <a name="input_admin_ssh_public_keys"></a> [admin\_ssh\_public\_keys](#input\_admin\_ssh\_public\_keys) | Public SSH keys only; the matching private keys stay outside this repo. cloud-init and baseline write all of them to the admin account. The first entry is the operator key and the only one registered with the provider: changing it replaces the node, while adding, removing or reordering later entries does not. | `list(string)` | n/a | yes |
| <a name="input_admin_user"></a> [admin\_user](#input\_admin\_user) | Non-root user created by cloud-init for SSH and Ansible access. | `string` | `"deploy"` | no |
| <a name="input_allowed_ssh_cidrs"></a> [allowed\_ssh\_cidrs](#input\_allowed\_ssh\_cidrs) | Source CIDRs allowed to reach ssh\_port/tcp. | `list(string)` | n/a | yes |
| <a name="input_build_env"></a> [build\_env](#input\_build\_env) | Free-form label baked into /etc/vpn-build-id by cloud-init. | `string` | `"prod"` | no |
| <a name="input_dns_zone"></a> [dns\_zone](#input\_dns\_zone) | Existing Vultr DNS zone for the explicitly managed records. | `string` | `""` | no |
| <a name="input_enable_backups"></a> [enable\_backups](#input\_enable\_backups) | Enable provider-side server backups with a daily 03:00 UTC schedule. Off by default: Vultr snapshots are unencrypted and bypass the restic+age backup chain. | `bool` | `false` | no |
| <a name="input_enable_hysteria"></a> [enable\_hysteria](#input\_enable\_hysteria) | Include the Hysteria2 UDP/443 listener in the legacy default set. Explicit public\_listeners ignore this toggle; add hysteria there directly. | `bool` | `true` | no |
| <a name="input_enable_ipv6"></a> [enable\_ipv6](#input\_enable\_ipv6) | Allocate and expose a public IPv6 address. | `bool` | `true` | no |
| <a name="input_labels"></a> [labels](#input\_labels) | Provider-specific resource tags/labels. | `map(string)` | `{}` | no |
| <a name="input_managed_dns_records"></a> [managed\_dns\_records](#input\_managed\_dns\_records) | A, AAAA, CNAME, TXT and CAA records in dns\_zone, keyed by stable operator IDs. Import existing records before applying. | <pre>map(object({<br/>    name     = string<br/>    type     = string<br/>    data     = string<br/>    ttl      = number<br/>    priority = optional(number)<br/>  }))</pre> | `{}` | no |
| <a name="input_nginx_xhttp_public_port"></a> [nginx\_xhttp\_public\_port](#input\_nginx\_xhttp\_public\_port) | Public TCP port for nginx-xhttp. Keep this in sync with Ansible nginx\_xhttp\_public\_port. | `number` | `8443` | no |
| <a name="input_os_id"></a> [os\_id](#input\_os\_id) | Vultr OS id, e.g. Debian or Ubuntu image id from `vultr-cli os list`. | `number` | n/a | yes |
| <a name="input_plan"></a> [plan](#input\_plan) | Vultr plan slug, e.g. vc2-1c-1gb or vhf-1c-1gb. | `string` | n/a | yes |
| <a name="input_plan_backend_scope"></a> [plan\_backend\_scope](#input\_plan\_backend\_scope) | Provider, workspace and backend configuration digest supplied by the OpenTofu wrapper. | `string` | n/a | yes |
| <a name="input_public_listeners"></a> [public\_listeners](#input\_public\_listeners) | Public TCP/UDP listeners allowed at the provider edge. Specify exactly one of port or port\_range for each entry. Optional family (ipv4, ipv6 or dual; absent means dual) limits the entry to one address family at every layer. | <pre>list(object({<br/>    name       = string<br/>    protocol   = string<br/>    port       = optional(number)<br/>    port_range = optional(string)<br/>    family     = optional(string)<br/>  }))</pre> | `[]` | no |
| <a name="input_region"></a> [region](#input\_region) | Vultr region, e.g. ams, fra, lhr. | `string` | n/a | yes |
| <a name="input_server_name"></a> [server\_name](#input\_server\_name) | Hostname / Terraform name of the VPS. | `string` | n/a | yes |
| <a name="input_service_ipv4_generations"></a> [service\_ipv4\_generations](#input\_service\_ipv4\_generations) | Ordered names of movable public IPv4 addresses (reserved IPs attached to the instance) that carry client traffic on this server. The last name is the client endpoint; an earlier name stays attached while devices move to the new address. Empty keeps the main IPv4 as the client endpoint. | `list(string)` | `[]` | no |
| <a name="input_ssh_port"></a> [ssh\_port](#input\_ssh\_port) | Effective SSH listener port configured by cloud-init and opened at the provider edge. | `number` | `22` | no |
| <a name="input_state_passphrase"></a> [state\_passphrase](#input\_state\_passphrase) | State and plan encryption passphrase, from TF\_VAR\_state\_passphrase only. | `string` | n/a | yes |
| <a name="input_use_legacy_public_listeners"></a> [use\_legacy\_public\_listeners](#input\_use\_legacy\_public\_listeners) | Opt-in to the historical implicit listener set when public\_listeners is empty. New environments must define public\_listeners explicitly; an empty effective contract fails the plan. | `bool` | `false` | no |

## Outputs

| Name | Description |
| ---- | ----------- |
| <a name="output_admin_user"></a> [admin\_user](#output\_admin\_user) | n/a |
| <a name="output_honeypot_ipv4"></a> [honeypot\_ipv4](#output\_honeypot\_ipv4) | Secondary public IPv4 used by the honeypot when additional\_public\_ip = true. Null when not allocated. |
| <a name="output_nat_source_port_range"></a> [nat\_source\_port\_range](#output\_nat\_source\_port\_range) | No provider-edge source-port translation constraint. |
| <a name="output_public_listeners"></a> [public\_listeners](#output\_public\_listeners) | Canonical public listener contract enforced by the provider firewall. |
| <a name="output_server_hostname"></a> [server\_hostname](#output\_server\_hostname) | n/a |
| <a name="output_server_instance_sha256"></a> [server\_instance\_sha256](#output\_server\_instance\_sha256) | Identity of this server generation for per-node verification. |
| <a name="output_server_ipv4"></a> [server\_ipv4](#output\_server\_ipv4) | Public IPv4 address (primary). |
| <a name="output_server_ipv6"></a> [server\_ipv6](#output\_server\_ipv6) | Public IPv6 address (may be null if disabled). |
| <a name="output_service_ipv4"></a> [service\_ipv4](#output\_service\_ipv4) | Client endpoint IPv4: the newest service address, or the main IPv4 when none is attached. |
| <a name="output_service_ipv4_addresses"></a> [service\_ipv4\_addresses](#output\_service\_ipv4\_addresses) | Movable client-traffic IPv4 addresses attached to the instance, in generation order. Empty when the main IPv4 carries client traffic. |
| <a name="output_ssh_port"></a> [ssh\_port](#output\_ssh\_port) | Effective SSH listener port. |
| <a name="output_zone"></a> [zone](#output\_zone) | Provider-specific zone/region/location identifier. |
<!-- END_TF_DOCS -->

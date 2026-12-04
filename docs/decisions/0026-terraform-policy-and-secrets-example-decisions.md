# 0026 — Terraform root, plan policy and secrets example decisions

> **Status:** Current · **Type:** decision · **Tier:** —

Status: Accepted — 2026-12-04

## Context

This record covers the secrets example (`secrets/prod.secrets.example.yaml`), the inert exception root under `terraform/exception/`, the egress proxy root under `terraform/ops/`, the Conftest plan policies under `terraform/policy/` and the provider roots under `terraform/providers/`. Some of their non-obvious choices were recorded only as source comments. The comment ban removed those comments. This record keeps the decisions that no other document holds. Facts that already have a home stay there: [the Terraform layer notes](../../terraform/CLAUDE.md), [the plan policy reference](../../terraform/policy/README.md), [the provider notes](../reference/provider-notes.md) and the per-root `CLAUDE.md` files.

## Decision

### Secrets example and transport defaults

#### A borrowed REALITY target meets six selection criteria

Choose a borrowed target (`xray.target` and `xray.server_names`) that meets all of these criteria, and run `make validate-target` before `make plan`:

1. It speaks TLS 1.3 and negotiates ALPN `h2`.
2. Its certificate SAN covers every candidate hostname.
3. Its address is in an ASN close to the VPS in hoster class. `NODE_ADDRESS=<node address> make validate-target` reports `target_network`, and the production preflight refuses `different_asn` unless `tls_identity_exception` records a reason.
4. It is not on the over-template list. `scripts/scan-reality-targets.sh` (`OVERUSED_RE`) drops these names and `scripts/spot-check-secrets.py` (`OVERUSED_TARGETS`) flags them.
5. `GET /` returns a real HTTP/2 page: no redirect loop and no empty body.
6. It is not a CDN edge inside the filtered network that peers through a transit network ([CDN is not the filtered-path baseline](0001-cdn-not-filtered-path-baseline.md)).

Active L7 fingerprinting can tell a target that fails one of these criteria apart from genuine traffic to that site. [REALITY target monitoring](../reference/reality-target-monitoring.md) and the quickstart describe parts of this list; this record is the one place that lists all six. Criteria 5 and 6 are operator checks: the validator accepts a 2xx, 3xx, 403 or 404 status and does not test for redirect loops, empty bodies or CDN placement.

Applies to: `secrets/prod.secrets.example.yaml` (`xray.target`, `xray.server_names`), `scripts/validate-reality-target.sh`, `scripts/reality_target_validation.py`, `scripts/scan-reality-targets.sh`, `scripts/spot-check-secrets.py`, `ansible/playbooks/tasks/tls-identity-preflight.yml`.

#### Hysteria Salamander obfuscation stays off by default

`hysteria.salamander_enabled` stays `false` unless vanilla Hysteria2 is observed being classified on a target network. Salamander replaces the QUIC-like Hysteria2 fingerprint with high-entropy UDP, and high-entropy UDP can itself be a classification signal. The threat model states that Salamander is opt-in; this is the reason.

Applies to: `secrets/prod.secrets.example.yaml` (`hysteria.salamander_enabled`), `ansible/roles/hysteria/`.

### Inert exception root

#### The cascade plan initializes only after the attestation gate

When the root has no `.terraform` directory, `plan.sh` runs `tofu init -input=false -lockfile=readonly` before the plan. Without it, a fresh clone fails validate or plan with an unclear error about uncached provider packages. The init step stays after the confirmation literal check and after `scripts/check-cascade-attestation.py`, so no `tofu` command runs before the gate passes.

Applies to: `terraform/exception/cascade-ingress/plan.sh`.

#### The inert root encrypts state and plans like every other root

The root keeps its local backend from `versions.tf` and still enforces client-side state and plan encryption with `TF_VAR_state_passphrase`. A future live adapter then cannot leave plaintext state behind.

Applies to: `terraform/exception/cascade-ingress/state.tf`.

### Egress proxy root

#### The egress edge opens only ICMP and management SSH, and has no public IPv6

The provider firewall admits only ICMP and SSH from `allowed_ssh_cidrs`. The proxy listens on its Tailnet address, and Tailscale needs no inbound provider rule, so nothing else is open at the provider edge. The server sets `ipv6_enabled = false`: provider API allowlists name exactly one IPv4 address, and an IPv6 egress path would bypass them.

Applies to: `terraform/ops/egress-proxy/main.tf` (`hcloud_firewall.egress`, `hcloud_server.egress` `public_net`).

#### The egress tests prove address retention through an unmocked address

The `hcloud_primary_ip` mock sets only `id`, not `ip_address`. A replaced primary IP would get a new random mock value, and a primary IP planned for replacement has an unknown address. The `server_replacement_keeps_address` run changes `ssh_port`, which replaces the server, and asserts that `server_ipv4` is known and non-empty; that assertion fails if the address would be replaced.

Applies to: `terraform/ops/egress-proxy/tests/egress.tftest.hcl`.

### Plan policies

#### Uncertain selectors and omitted sources fail closed

An omitted, unknown or malformed port selector matches every port, including management ports. An UpCloud rule without `destination_port_start` and `destination_port_end` covers every port, because UpCloud accepts an omitted destination as all ports. An `hcloud_firewall` rule with absent or empty `source_ips` is world-open on IPv4 and IPv6, because Hetzner reads an omitted source set as unrestricted on both families. Exposure checks must refuse an uncertain rule, not pass it.

An `hcloud_firewall` SSH rule with empty or omitted `source_ips` has its own deny rule. The per-source check iterates `source_ips` and has nothing to evaluate for an empty list, so without that rule an unrestricted SSH rule would pass.

Applies to: `terraform/policy/firewall.rego` (`port_contains`, `upcloud_port_contains`, `hcloud_is_world`), `terraform/policy/listener_family.rego` (`hcloud_families`, `hcloud_unrestricted`), `terraform/policy/ssh_cidrs.rego` (hcloud unrestricted-source deny rule).

#### Selector functions evaluate every input without errors or conflicts

`port_contains` must evaluate null, empty, non-numeric, zero, fractional and out-of-range selectors without a builtin error and match each of them. The regular expression checks run before every `to_number`, because an evaluation error does not fail closed. In `selector_bounds`, each shape branch requires `firewall.valid_selector` and the every-port branch requires its negation, so exactly one branch matches. An out-of-range or reversed selector used to match a shape branch and the every-port branch; the function conflict stopped the whole evaluation instead of denying the rule.

Applies to: `terraform/policy/firewall.rego`, `terraform/policy/firewall_test.rego` (`test_unknown_or_malformed_selectors_cover_management`), `terraform/policy/listener_family.rego` (`selector_bounds`), `terraform/policy/listener_family_test.rego` (out-of-range and reversed selector tests).

#### The management port comes from the plan variables and is checked again

`admin_port` reads `input.variables.ssh_port.value` without a fallback. Every provider root and the egress root declare `ssh_port` with a default, so their plan JSON always carries it, and `scripts/check-tf-plan.sh` refuses an empty evaluation. `ssh_cidrs` refuses a plan with any firewall resource whose `ssh_port` is not a known integer within 1..65535. A saved plan can predate the root input validation, and an unknown or fractional port cannot identify the guest listener.

Applies to: `terraform/policy/admin_port.rego`, `terraform/policy/ssh_cidrs.rego` (`valid_ssh_port`).

#### SSH source checks read structure, never descriptive text

An UpCloud SSH accept rule passes only when its source interval lies inside one entry of `var.allowed_ssh_cidrs`; the rule's `comment` is never read. Conftest is the only offline enforcement point for this provider, so a missing or reworded comment must not bypass the gate. `net.cidr_contains` accepts both bare hosts and nested CIDRs. The Scaleway SSH denial reads `ip_range` through `object.get` with a placeholder default. In Rego, `rule.ip_range` is undefined for an omitted range, which makes the whole deny body undefined and drops the denial without a message.

Applies to: `terraform/policy/ssh_cidrs.rego` (UpCloud and Scaleway SSH deny rules, `source_allowed`, `upcloud_interval_allowed`).

#### The user_data secret pattern is line-anchored, with a known Hetzner blind spot

`secret_pattern` matches, on any line (`(?m)`), a keyword from `password`, `passwd`, `token`, `api_key`, `auth_key` and `secret` with an optional list dash, quotes and identifier prefix, followed by `:` or `=` and six or more characters that are neither whitespace nor quotes. The match ignores case. It also matches a PEM private key block, an age identity, a Tailscale key or a VLESS share link anywhere in the text. The bare word `key` is excluded, and line anchoring avoids false positives on `ssh_authorized_keys` and `ssh-ed25519` lines. The identifier prefix and quotes exist because `yamlencode()` quotes keys, cloud-init account passwords (`passwd`, `hashed_passwd`, `plain_text_passwd`) are secrets, and prefixed names such as `hcloud_token` and `tailscale_auth_key` are secrets. Before the multiline flag only the first line was checked, and before the prefix rule prefixed keys passed.

The Hetzner provider stores only a hash of `user_data` in the plan, so this policy cannot see Hetzner user data. The Hetzner root renders the shared cloud-init template from non-secret inputs only (admin user, public keys, SSH port, build environment and the bootstrap helper), and the unit tests of the rendered template are the only check of that content. The share-link fixture in the policy test builds its scheme with `sprintf` at run time, because a literal share link would trip the repository secret scanner.

Applies to: `terraform/policy/no_secrets_in_user_data.rego` (`secret_pattern`), `terraform/policy/no_secrets_in_user_data_test.rego`.

#### The metadata rule denies only an explicit false

The metadata rule applies to `upcloud_server`, `hcloud_server`, `vultr_instance` and `scaleway_instance_server`, but denies only when the plan sets `metadata` to `false`. `upcloud_server` exposes metadata as a top-level boolean. `hcloud_server` and `vultr_instance` do not show a metadata attribute in plan JSON because metadata is always on for those platforms, and `scaleway_instance_server` plans carry none either, so a rule that requires the attribute would refuse valid plans.

Applies to: `terraform/policy/server_metadata.rego`.

### Provider roots

#### Provider labels carry only ownership and environment

Hetzner and UpCloud base labels carry only `managed_by` and `env`, and Vultr and Scaleway base tags carry only `terraform` and the build environment, merged with operator labels. Role and provisioner labels (`vpn`, `ansible`) are omitted. They tell the provider's analytics what the workload is, which matters under the fingerprinting threat model. The kept values serve cost allocation and operational filtering.

Applies to: `terraform/providers/hetzner/main.tf` (`local.base_labels`), `terraform/providers/upcloud/main.tf` (`local.base_labels`), `terraform/providers/vultr/main.tf` (`local.base_tags`), `terraform/providers/scaleway/main.tf` (`local.base_tags`).

#### Hetzner and Vultr rely on the implicit edge default-deny

The Hetzner and Vultr roots emit no drop-all rule. `hcloud_firewall` and Vultr firewall groups are allowlist-only, and the provider edge drops inbound traffic that matches no rule. Public listener rules intentionally carry world sources (`0.0.0.0/0`, `::/0`) for each address family their listener states. An SSH rule with a world source would defeat the implicit default-deny for the SSH port, so SSH rules always carry a CIDR constraint, and the `firewall_ssh_carries_cidr_constraint` run in each root asserts it.

Applies to: `terraform/providers/hetzner/firewall.tf`, `terraform/providers/hetzner/tests/firewall.tftest.hcl`, `terraform/providers/vultr/firewall.tf`, `terraform/providers/vultr/tests/firewall.tftest.hcl`.

#### Scaleway SSH CIDRs are rewritten to network form

Each `allowed_ssh_cidrs` entry becomes `cidrhost(cidr, 0)/<prefix>` before it reaches the security group. The Scaleway provider rejects an `ip_range` that is not its canonical network form, while the root admits host bits and any IPv6 spelling like the other roots. Canonical input passes through unchanged, so existing environments, which already passed the provider check, keep the exact stored `ip_range` values. Host-bit and non-canonical IPv6 inputs reach the security group as distinct canonical networks.

Applies to: `terraform/providers/scaleway/firewall.tf` (`local.ssh_cidrs`), `terraform/providers/scaleway/tests/firewall.tftest.hcl` (`firewall_ssh_cidrs_are_canonical_networks`, `firewall_ssh_count_matches_allowed_cidrs`).

#### First adoption reads the last cloud-init user

The Scaleway and Vultr postconditions compare the admin username and the type and body of the first authorized key from the last entry of the retained `user_data` `users` list. They do not compare helper data. They guard first adoption, when existing nodes that predate the digest guards meet those guards for the first time. Nodes created before the stock account was dropped keep the admin entry at index 1, newer nodes at index 0, so the last entry is the admin in both.

Applies to: `terraform/providers/scaleway/main.tf` (`scaleway_instance_server.vpn` postcondition), `terraform/providers/vultr/main.tf` (`vultr_instance.vpn` postcondition).

#### The stateless UpCloud firewall admits DHCP replies explicitly

The ruleset accepts DHCPv4 replies (UDP source 67 to destination 68) and DHCPv6 replies (UDP source 547 to destination 546) before the default drop. DHCP replies use fixed client ports outside the Linux ephemeral range, so the return rules do not cover them, and cloud-init needs them before it can rely on public and utility networking.

Applies to: `terraform/providers/upcloud/firewall.tf` (`upcloud_firewall_rules.vpn`).

#### The UpCloud ruleset states an explicit allow-all outbound rule

The provider ruleset ends with an accept for all outbound traffic. This avoids a dependency on an account or console default when the stateless ruleset is activated. Guest nftables owns egress policy, not the provider edge.

Applies to: `terraform/providers/upcloud/firewall.tf` (`upcloud_firewall_rules.vpn`).

#### A legacy XHTTP port of 443 adds no second TCP/443 rule

When the legacy XHTTP port equals 443, the listener set groups listeners by protocol and port and emits no separate TCP/443 `nginx-xhttp` rule, because the REALITY rule already opens TCP/443. UpCloud rejects a firewall rule set with a duplicated rule at apply time, and a mock-provider plan cannot detect that.

Applies to: `terraform/providers/upcloud/listeners.tf` (`public_listener_rule_groups`), `terraform/providers/upcloud/tests/firewall.tftest.hcl` (`firewall_skips_xhttp_port_when_equal_to_443`).

#### UpCloud mock tests override the interface address and MAC

The floating-IP test overrides `upcloud_server.vpn` `network_interface` with a fixed valid IP and MAC address. The UpCloud provider validates MAC syntax during planning, and the random strings that the mock provider generates for computed values fail that validation.

Applies to: `terraform/providers/upcloud/tests/server.tftest.hcl` (`service_ipv4_generations_attach_movable_addresses`).

## Consequences

- A change to `terraform/policy/` must keep every uncertain input (omitted, unknown, malformed or out-of-range selectors, empty source sets, a missing management port) on the deny side, and must keep selector functions total and free of conflicts. A policy that errors or goes undefined on such input passes a plan that it should refuse.
- Plan policies must read rule structure, never comments or descriptions, and must read optional fields through `object.get` when a deny message uses them.
- `secret_pattern` cannot see Hetzner user data. Keep the rendered cloud-init tests in place, and do not loosen the line anchoring or the bare-`key` exclusion without a new false-positive analysis.
- The Hetzner, Vultr and egress roots depend on the provider's implicit default-deny. Adding a world-open SSH source, or any rule that the listener contract does not name, opens that port at the edge.
- Removing the UpCloud DHCP accepts breaks address renewal on a node with an active provider firewall. Removing the outbound accept makes egress depend on an account default.
- Adding role or provisioner labels to provider resources gives the provider a workload signal.
- Normalizing Scaleway CIDRs differently rewrites the stored SSH rules of existing security groups. Comparing a fixed cloud-init `users` index in Vultr or Scaleway refuses the nodes whose admin entry sits at the other index.
- Moving the cascade init step before the attestation check, or removing state encryption from the inert root, weakens the exception gate.
- Giving the egress server public IPv6, or mocking `ip_address` in the egress tests, removes the guarantees that the provider API allowlists and the retention test depend on.

## Alternatives considered

- Requiring an explicit `metadata = true` attribute on every server resource was rejected: Hetzner and Vultr plans do not carry the attribute, so the rule would refuse valid plans.
- Trusting the UpCloud rule comment to identify the SSH rule was rejected: a missing or reworded comment would bypass the only offline gate for that provider.
- A literal share-link fixture was rejected because it trips the repository secret scanner.

The comments recorded no other alternatives.

# terraform/providers/upcloud — primary provider root

## Design decisions

An explicit observer requires one encrypted 10 GB Archive backup volume at a separate device slot. VPN nodes retain zero extra observer storage. Independent filesystem and private-path admission remain guest checks, not Terraform success.

The legacy listener set opens no AmneziaWG port: each instance has a generated
port that only an explicit `public_listeners` entry opens.

REALITY alternate listeners are opt-in: examples and the legacy listener set
only declare the primary port. An enabled `xray_fallback_port` also requires an
explicit matching `public_listeners` entry; runtime/provider parity stays strict.

Enabled provider filtering exports its exact return range as
`nat_source_port_range`. Inventory passes it as `terraform_nat_source_port_range`;
AWG and split-hop egress remap forwarded TCP/UDP source ports into that range.
Client ports below and above the host ephemeral range cannot otherwise receive
replies. Keep the provider SSH exclusion and guest stateful filter unchanged.
The applied output is mandatory even when filtering is disabled; its empty
value is the accepted disabled state. Missing output refuses publication.

**Per-provider root, identical outputs** — Terraform module sources cannot be
variable-driven, so each provider gets its own root. The output schema
(`server_ipv4`, `server_ipv6`, `admin_user`, `ssh_port`, `server_hostname`) is fixed
across providers so `scripts/render-inventory.sh` is provider-neutral.

**Encrypted remote state** — see `terraform/CLAUDE.md`; recovery is in
`docs/how-to/incident.md`, "State loss".

**Secondary public IP is opt-in** — `additional_public_ip = true` allocates a
second public IPv4 interface for the honeypot role. Client address rotation uses
`service_ipv4_generations`: floating IPs bound to the primary public IPv4
interface MAC, so the server's interfaces never change.

**Explicit address families** — every public interface declares IPv4 or IPv6.
The provider schema may otherwise leave the family unknown during planning,
which makes interface-count policy and IPv6-disable tests ambiguous.

**Two-phase provider firewall** — UpCloud Public & Utility filtering is
stateless. Terraform manages the full ruleset from the first apply, but the
server-level firewall flag defaults off until guest nftables and strict SSH are
verified. Promotion is an explicit in-place update with dual-stack TCP/UDP
return rules limited to the host ephemeral range.

**Disposable CI host-key trust** — optional `ci_ssh_seed` imports one private
ext4 image through the pinned provider's native `direct_upload` storage import.
The seed and root disk are encrypted, backups are disabled, and the guest binds
the installed key to its public digest before SSH bootstrap can complete. Only
public metadata and the private image path/hash enter Terraform. Keep apply
output private: provider errors may contain a temporary uploader capability.
Destroy authorization includes the exact seed storage UUID and its absence.

## What's done well

- **Inputs are typed** — every variable has a `type` and `validation` block
  where the shape is constrained (CIDR, region, plan).
- **Outputs are minimal** — only what `render-inventory.sh` needs.
- **No `local-exec`** — TF stays declarative; cloud-init and Ansible own the
  imperative side.


Small Starter plans use their exact bundled Standard disk size (10, 20 or 30 GB). The root selects the Standard tier explicitly, so the provider cannot add a MaxIOPS surcharge. A management-only observer sets `node_purpose = "observer"`, `public_listeners = []`, `use_legacy_public_listeners = false` and `enable_hysteria = false`; it is not a VPN fleet node.

## Pitfalls

- **Provider refreshes preserve platform verification** — update the reviewed
  5.x baseline and generated lock together, retaining checksums for Linux amd64,
  Linux arm64 and Darwin arm64. Mock tests establish configuration shape only.

- **Port inputs are integers** — singleton and legacy XHTTP ports reject
  fractions before provider calls. Legacy collision tests clear explicit listeners
  so they exercise the effective legacy contract.

- **SSH stays outside stateless return ports** — `ssh_port` cannot be inside
  `provider_return_ephemeral_ports`, even with provider filtering disabled.
  Otherwise promotion would admit management traffic through the return rules.

- **Example listener completeness** — the explicit staging/prod contracts include
  HTTP/80 for the nginx public-site redirect. Deploy compares the provider
  contract with the runtime manifest and fails closed when this port is absent.
- **UpCloud plan names change** — `STARTER-2xCPU-4GB` and the legacy
  `DEV-2xCPU-4GB` are distinct SKUs with different bundled storage and prices.
  Pin the authenticated catalog's exact SKU; never alias one to the other or
  accept arbitrary input. Existing supported legacy inputs remain unchanged.
- **Admin user is provisioned twice by design** — the server `login` block
  and cloud-init `users` both create `admin_user`. The login block delivers
  SSH access even when cloud-init fails; cloud-init owns sshd hardening.
  Do not drop either path without replacing its guarantee.
- **The login block is exact bootstrap identity** — the pinned provider marks
  `login` RequiresReplace, so a change of `admin_user` or of the first key's
  text, comment and trailing newline included, plans a server replacement that
  `prevent_destroy` refuses. This is why the root needs no `terraform_data`
  identity triggers. Comment-insensitive identity, as on Vultr and Scaleway, is
  deferred: normalizing `login.keys` would replace every node whose stored key
  has a comment. A no-op migration needs `ignore_changes = [login]` plus a plan
  postcondition on the user and the key type and body, which moves the refusal
  from `prevent_destroy` to the postcondition; a new trigger resource is not
  one, because its creation itself triggers the replacement.
- **Storage size is in GiB** — if you pass `50` thinking GB, you get the
  smaller billing tier silently.
- **Region affects filtered-path latency more than provider** — Helsinki / Frankfurt /
  Amsterdam are baseline; LON / NYC add jitter the cohort tuning won't fix.
- **UDP/443 edge rule ≠ UDP delivery** — `firewall.tf` opens UDP/443 through
  the `hysteria` entry in `public_listeners` (v4+v6; `enable_hysteria` only
  feeds the legacy fallback), but a present rule does not guarantee the provider
  network delivers inbound UDP. After deploy, verify externally with
  `make burn-check` (QUIC probe); on-host `nft`/`ss` ACCEPT is not evidence.
  See `docs/reference/provider-notes.md` → "UDP/443 edge reachability".
- **Return rule ≠ established-state proof** — the provider accepts packets to
  the configured ephemeral range because it cannot track flows. Never activate
  it before guest nftables is verified, and keep the Terraform range equal to
  the host-originated traffic range. Forwarded TCP/UDP is explicitly remapped into
  the exported range rather than inheriting client source ports.

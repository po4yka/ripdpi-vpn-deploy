# Runbook: stand up a split-hop pilot

> **Status:** Current · **Type:** how-to · **Tier:** RESEARCH · **Reviewed:** 2026-11-05

## Purpose and scope

Stand up the two-node split-hop research topology from [decision 0003](../decisions/0003-split-hop-relay-topology.md) to prove the ingress and egress separation, not to migrate family production traffic.

Both halves are Ansible-managed. By default the ingress role policy-routes only dedicated probe-matrix runtime users. [Family egress scope](#6-family-egress-scope) extends it to every Xray, Hysteria and AmneziaWG recipient flow on Node A; it stays RESEARCH tier and needs its own staging evidence.

```mermaid
flowchart LR
  P["probe-matrix runtime users (Node A)"] -->|"fwmark 1, routing table 200"| A["Node A: ingress, shop0 10.200.0.1/30"]
  B["Node B: egress, shop0 10.200.0.2/32"] -->|"WireGuard handshake, initiator with keepalive"| A
  A -->|"marked traffic through the tunnel"| B
  B -->|"NAT to the public internet"| T["target"]
```

Node B starts the tunnel. Node A only answers, so it has no `Endpoint` and no keepalive for the peer.

## Preconditions

- Two disposable VPS environments with separate provider state and SOPS scopes: Node A through any supported Terraform root, Node B through the UpCloud root, the only root with a listener-free `split-hop-egress` node purpose.
- Node A's typed `public_listeners` contract admits `split_hop_ingress_listen_port` (default 51821) over UDP.
- SOPS + age and the operator SSH identity are configured as in `docs/reference/secrets.md`.
- WireGuard tools are available only for local key generation; Ansible installs them on both nodes.

## Authorization

Every target below that uses cloud credentials, inventory, SSH or decrypted secrets needs the operator's authorization for this environment, target and plan before it runs ([decision boundaries](../../AGENTS.md#decision-boundaries)). A reviewable plan or dry-run precedes every mutation. The pilot is RESEARCH tier: it runs on lab or staging hosts only and never in a family profile.

## 1. Generate node-specific keys

Run on the operator workstation in a mode-0700 directory:

```bash
umask 077
mkdir -p "$HOME/.config/vpn-provision/split-hop"
cd "$HOME/.config/vpn-provision/split-hop"
wg genkey | tee node-a.key | wg pubkey > node-a.pub
wg genkey | tee node-b.key | wg pubkey > node-b.pub
wg genpsk > shared.psk
```

Never share a private key between nodes. Load the values into the encrypted SOPS file for each node:

```yaml
# Node A only
split_hop_ingress_secrets:
  node_a_private_key: "<node-a.key>"
  node_b_public_key: "<node-b.pub>"
  preshared_key: "<shared.psk, or empty>"
```

```yaml
# Node B only
split_hop_egress_secrets:
  node_b_private_key: "<node-b.key>"
  node_a_public_key: "<node-a.pub>"
  node_a_public_ip: "<Node A public IPv4>"
  preshared_key: "<same shared.psk, or empty>"
```

Validate each encrypted file through its normal environment:

```bash
PROVIDER=<provider-a> ENV=<env-a> make decrypt validate-secrets clean
PROVIDER=<provider-b> ENV=<env-b> make decrypt validate-secrets clean
```

Delete the temporary key files after both encrypted files have been verified.

## 2. Configure Node B (egress)

Assign each node to a tracked cohort profile through `COHORTS` when you render its inventory. The deployment controller reads the per-host `vpn` map only from `ansible/group_vars/vpn-*.yml`: it does not read `host_vars`, and `ANSIBLE_EXTRA_VARS_FILE` refuses `vpn` and `allow_research_roles`. Each profile holds a complete `vpn` map, because the controller replaces the canonical map instead of merging it.

For disposable staging, Node B uses `vpn-split-hop-egress-staging`. For a lab cohort in another environment, copy that profile, which sets every toggle; the profile guard refuses an incomplete map. It differs from an ordinary profile in these values:

```yaml
allow_research_roles: [split-hop-egress]
vpn:
  enable_split_hop_egress: true
  enable_split_hop_ingress: false
  enable_xray_reality: false
  enable_nginx_xhttp: false
  enable_hysteria: false
  enable_amneziawg: false
```

Provision Node B on UpCloud with `node_purpose = "split-hop-egress"`, `public_listeners = []` and `enable_hysteria = false` in its private tfvars; the provider root then refuses any public protocol listener. Node B has no transport for a sentinel to probe, so its exact-alias `DEPLOY_PROMOTION_CONFIG_FILE` entry uses the [`no-public-listener` kind](../reference/protocol-liveness.md#nodes-that-publish-no-client-listener).

Prepare the [private deployment inputs](deploy.md#ordinary-re-deploy-recipe) for Node B. Replace the provider, environment and exact inventory alias in both commands.

```bash
review_b=$(mktemp -d "$HOME/.vpn-review.XXXXXXXX") || exit 1
make PROVIDER='<provider-b>' ENV='<env-b>' dry-run ANSIBLE_LIMIT='<alias-b>' ANSIBLE_TAGS= \
  DEPLOY_REVIEW_FILE="$review_b/runtime"
```

Stop on failure or unexpected changes. After you review the diff, deploy Node B in the same shell.

```bash
IFS= read -r digest_b < "${review_b:?missing Node B review}/runtime" &&
  make PROVIDER='<provider-b>' ENV='<env-b>' deploy ANSIBLE_LIMIT='<alias-b>' ANSIBLE_TAGS= \
    DEPLOY_REVIEW_SHA256="${digest_b:?missing Node B digest}"
```

Node B must have no client-facing transport listener. Its `shop0` peer has Node A as `Endpoint` and `PersistentKeepalive`, which makes B the initiator.

## 3. Configure Node A (ingress)

For disposable staging, Node A uses `vpn-split-hop-ingress-staging`: the `device-full-staging` transports plus the responder, without a probe target. The first deployment of a fresh staging node must still use `device-full-staging` alone, because the [disposable onboarding intent](../reference/protocol-liveness.md#first-onboarding-during-a-disposable-staging-deployment) admits only that cohort and `device-full-warp-staging`, never a split-hop cohort. UpCloud attaches IPv6 to a second interface, so a Node A with AmneziaWG needs `firewall_awg_uplink6_interface: eth1` in its private `ANSIBLE_EXTRA_VARS_FILE`. The deployment controller requires the provider listener contract to equal the runtime contract, so the first `device-full-staging` deployment refuses while Node A's private tfvars already list the `split-hop-ingress` UDP listener. Keep that entry out of `public_listeners` for the first deployment, then add it with a reviewed `plan`/`apply`, reissue the cleanup manifest and render the inventory again with the split-hop cohort before the next dry-run. For a lab cohort that runs the probe matrix, copy that profile and change these values:

```yaml
allow_research_roles: [split-hop-ingress, probe-matrix-target]
vpn:
  enable_split_hop_ingress: true
  enable_split_hop_egress: false
  enable_probe_matrix_target: true
```

If an existing owned probe target is used instead, omit `probe-matrix-target` from both the allowlist and toggles. Select Node A's private inputs and preview its changes. For each deployment stage, start with a fresh review directory.

```bash
review_a=$(mktemp -d "$HOME/.vpn-review.XXXXXXXX") || exit 1
make PROVIDER='<provider-a>' ENV='<env-a>' dry-run ANSIBLE_LIMIT='<alias-a>' ANSIBLE_TAGS= \
  DEPLOY_REVIEW_FILE="$review_a/runtime"
```

Stop on failure or unexpected changes. After you review the diff, deploy Node A in the same shell.

```bash
IFS= read -r digest_a < "${review_a:?missing Node A review}/runtime" &&
  make PROVIDER='<provider-a>' ENV='<env-a>' deploy ANSIBLE_LIMIT='<alias-a>' ANSIBLE_TAGS= \
    DEPLOY_REVIEW_SHA256="${digest_a:?missing Node A digest}"
```

Remove each private review file and its empty directory after use.

Node A's peer deliberately has no `Endpoint` and no keepalive. The role owns `/etc/wireguard/shop0.conf`, routing table 200, the fwmark rule, and nftables table `inet split_hop_ingress`; hand edits will be overwritten.

## 4. Verify the topology

On Node B, `wg show shop0` must report a recent handshake, increasing RX/TX, and persistent keepalive. On Node A, the same command must show the learned B endpoint without a configured keepalive.

On Node A, verify the managed policy:

```bash
sudo nft list table inet split_hop_ingress
ip rule show
ip route show table 200
```

Table 200 must hold `default dev shop0` and the fallback `unreachable default metric 4294967295`; the fwmark rule and the fallback stay while the tunnel is stopped. The role also installs `/etc/systemd/networkd.conf.d/50-split-hop-ingress.conf`; without it, a restart of systemd-networkd by an automatic update removes both and the boundary then drops all marked traffic.

Without family scope, the nftables rule must mark only new original-direction sockets owned by the dedicated probe runtime UIDs. Do not broaden it by hand; use [family egress scope](#6-family-egress-scope).

Generate permission-checked target profiles and run the authenticated matrix as described in `docs/how-to/probe-matrix.md`. A public-IP lookup alone is not sufficient evidence: preserve the redacted matrix verdict, handshake age, per-node flow classification, and direct-control result.

## 5. Observation and acceptance

Collect 24–72 hours of flow data from an independent observation point. The pilot passes only when:

1. B remains the WireGuard initiator throughout the window.
2. Authenticated split-hop cells pass while the direct control is healthy.
3. The per-node dual-role score stays below the selected research threshold.
4. Added latency and loss remain within the pilot's stated budget.
5. Removing B produces an explicit red result; local listener health is not misreported as end-to-end success.

Store only redacted evidence. Do not commit endpoints, provider account data, keys, client identifiers, raw flow logs, or labels tied to a carrier, operator, or geography.

## 6. Family egress scope

Family scope sends recipient traffic of every family transport on Node A through Node B: the `transport-normalizer` and `transport-gateway` users (all Xray and Hysteria recipient egress, including DoH lookups) and forwarded AmneziaWG originals. Node B needs no change. Enable it on Node A only, after steps 1-4 pass. For disposable staging, render Node A with the `vpn-split-hop-family-egress-staging` cohort. A long-lived live research pair uses the `vpn-split-hop-*-live` cohorts instead: they keep monitoring, watchdog and backup on Node A and stay outside the family profiles, and the liveness policy for Node A sets `awg_ipv6: ipv4-only`. A lab cohort copies the complete ingress profile and sets:

```yaml
vpn:
  enable_split_hop_ingress: true
  split_hop_family_egress: true
```

`site.yml` refuses the selector without the ingress responder and while Naive, Snell, DNS-Morph, Hysteria realm, WARP outbound or split-hop egress is enabled on Node A, because those transports open recipient sockets outside the guarded users. Converge Node A with the usual `make dry-run` and `make deploy`; the first family converge needs transport-egress users to exist, which a normal site run creates before the split-hop role.

Converge the ingress cohort first and confirm a fresh `shop0` handshake before the first family converge. The family guard sends deploy readiness checks, the transport canary and the liveness proof through the tunnel, so a family converge without a live tunnel cannot complete. The split-hop policy must also pass the transport-egress kernel audit, which refuses any packet change in a chain that POSTROUTING reaches; otherwise every transport-egress apply, verify and rollback on Node A fails. For a disposable staging pair, plan the whole sequence in one executor window ([run limits](../reference/protocol-liveness.md#disposable-staging-run-limits)).

A live research pair has no disposable executor. Node B (`vpn-split-hop-egress-live`) enables the `liveness-sentinel` role and becomes Node A's [independent cloud sentinel](deploy.md#use-an-independent-cloud-sentinel). The first Node A deploy uses `vpn-split-hop-ingress-live` with a `cloud-promotion-intent`; later deploys, including the family converge, use the published proof. Before the first family converge on a live Node A:

- Point `watchdog_secrets.reality_probe_url` at an owned origin outside Node A. `bootstrap-secrets.sh` writes Node A's own XHTTP host; family scope sends that request out through Node B, it does not return to Node A, and runtime acceptance refuses with `authenticated-traffic-refused`.
- Add the transport probe identities described in [deploy preconditions](deploy.md#preconditions). The live cohorts enable the watchdog, so Hysteria also needs its own `watchdog` client.
- Give P1 a hostname with both A and AAAA records for Node A. `make verify` checks that `nginx_xhttp.server_name` resolves to the node's public IPv6; a name derived from the IPv4 address (for example an `sslip.io` name) has no AAAA record and fails. Manage the records in an operator DNS zone through Terraform.
- Plan certificate renewal. nginx owns TCP/80 on Node A, so Hysteria's native ACME cannot run there. A DNS-01 certificate issued from the controller serves both nginx and Hysteria (Hysteria uses `nginx_xhttp.server_name` when it has no `server_name`), and it needs a manual renewal before expiry.

Behaviour to accept before any family use:

- The recipient sees Node B's address for P0, P1, Hysteria2 and AmneziaWG traffic, while clients keep connecting to Node A.
- Recipient IPv6 is refused; dual-stack names resolve to IPv4 through the direct gateway.
- With the tunnel stopped, every family transport stops carrying traffic and no recipient flow leaves Node A's uplink. Failure is immediate: Node A resets new TCP connects of the guarded users, and devices receive ICMP host unreachable (rate-limited by the kernel). The firewall keeps this boundary even if the split-hop table is removed, once the transport users exist.
- Deploys, the transport canary and watchdog probes traverse the tunnel, so a Node B outage fails Node A's deploy and raises transport alerts.

Rollback: return Node A to a cohort with `split_hop_family_egress: false` and converge it; AmneziaWG forwarding and NAT return to the uplink.

## Tear-down

Move both nodes to cohorts with both enable toggles false and without the allowlist entries. The current roles are skipped when disabled and do not remove already-created files or services, so a toggle-only redeploy is not a complete cleanup. End the pilot by destroying its disposable provider environments; do not repurpose those nodes or invent broad firewall cleanup commands in this runbook.

## Verification

[Verify the topology](#4-verify-the-topology) and [observation and acceptance](#5-observation-and-acceptance) define the evidence; a passing pilot proves the research topology only.

## Rollback

[Tear-down](#tear-down) removes both nodes and their policy routing. The family profiles are untouched by the pilot, so there is nothing to roll back on production hosts.

## Evidence to record

The two node identities (aliases only), the probe-matrix observations, the acceptance verdict and the tear-down confirmation, attached to the research task.

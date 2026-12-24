# Restricted Tailnet management

> **Status:** Current · **Type:** how-to · **Tier:** — · **Reviewed:** 2026-11-05

This opt-in role adds a second path to the existing OpenSSH listener. It does not enable Tailscale SSH, replace host keys, change the SSH port, take over DNS or routes, advertise routes or an exit node, or manage the Tailnet ACL policy. The one exception is the egress node (group `egress`, `tag:egress`): it advertises exactly its CI SSH relay `/32` routes, and the Tailnet check requires that exact set (see [the egress proxy guide](egress-proxy.md)). Public emergency SSH remains a separate required path.

## Configure source policy

Set the toggle in the complete `vpn` map of the reviewed cohort profile, and list the exact approved Tailnet device addresses. Do not add a `vpn` map with this toggle alone: a later map replaces the profile map, so the deployment refuses it as incomplete.

```yaml
vpn:
  enable_tailnet_management: true
tailnet_management:
  approved_sources:
    - 100.64.10.20
    - fd7a:115c:a1e0::1234
```

Entries are individual canonical addresses, not CIDRs. IPv4 must belong to `100.64.0.0/10`; IPv6 must belong to `fd7a:115c:a1e0::/48`. The guest firewall opens only those sources on `tailscale0` and the effective existing sshd port. An empty, duplicate, noncanonical or out-of-range list refuses locally before the first host write.

The production profiles `vpn-p0-minimal`, `vpn-p0-self-steal`, `vpn-p1-web`, `vpn-p2-udp` and `vpn-device-full-tailnet`, the live split-hop profiles, and the staging and CI profiles that need it enable this role explicitly. `group_vars/all.yml` keeps the toggle false and `approved_sources` empty. Thus every other cohort stays inert, and each enabled node needs its exact controller addresses in a private extra-vars file. Changing the controller device or Tailnet addresses requires updating the saved Tailnet ACL and these exact sources together, then repeating staging and serial live acceptance.

Review the complete Tailnet ACL or grants document separately. An additive narrow rule does not neutralize an existing broad grant. Applying that policy is an external authorization change: review a fresh complete diff at action time. Existing explicit authorization can cover that exact policy change; obtain a new decision if it falls outside the approved scope. Preserve the policy digest and exact-source checks regardless of conversational authorization.

## Bootstrap one node

The required `build_environment` is distinct from the exact Terraform workspace. Inventory emits it as `vpn_build_environment` from `var.build_env`; the read-only guest probe checks the root-owned `/etc/vpn-build-id` before access writes. Named permanent workspaces retain their names. Every disposable workspace still requires its exact cleanup manifest, regardless of the build label.

First enrollment uses `make bootstrap-tailnet`, not ordinary deploy. Before any guest writes on disposable staging, create the exact-state cleanup manifest described in [ci-real-deploy.md](ci-real-deploy.md#uuid-bound-operator-staging-cleanup). Wait for cloud-init, acquire and verify the public host-key pin, and install the exact SSH recovery foundation through `make install-ssh-recovery` in the approved exclusive window. Bootstrap refuses a dirty or mismatched source.

Create an operator-owned mode-`0600` JSON config in a private directory. Its exact fields are:

| Field | Required value |
|---|---|
| `schema_version` | Integer `3` |
| `inventory_path`, `inventory_section` | Absolute source inventory path and explicit `vpn`, `observability-kuma`, `egress` or `payload-origin` section. The observer, the egress node and the payload origin stay outside the VPN fleet. |
| `environment`, `provider` | Exact routed Terraform workspace, including named permanent workspaces; `upcloud`, `scaleway` or `vultr`, only `egress-proxy` for the `egress` section (production only, see [egress-proxy.md](egress-proxy.md#first-enrollment)); or only `hetzner` for the `payload-origin` section (see [payload-origin.md](payload-origin.md)). Disposable `ci-staging-*` workspaces always require their manifest; disposable Scaleway is unsupported. |
| `build_environment` | Canonical `vpn_build_environment` emitted by inventory and matching `/etc/vpn-build-id`; named permanent workspaces require `prod` |
| `inventory_alias`, `public_address`, `ssh_port` | One exact canonical inventory node and its current public SSH endpoint |
| `host_key_sha256` | Lowercase hex SHA256 of the decoded pinned Ed25519 public-key blob |
| `public_sources` | Exact observed controller public source IPs, not CIDRs |
| `approved_sources` | Exact reviewed Tailnet controller IPs, matching the later cohort policy |
| `source_revision`, `deployable_digest` | Clean source revision and deployable digest from `scripts/deploy-source-identity.sh --identity` |
| `known_hosts` | Absolute path to the verified known-hosts file, keyed by the inventory host-key alias |
| `cleanup_manifest` | Absolute current exact-state staging manifest path; JSON `null` for production |
| `policy_approval` | JSON `null` for the canonical/empty layout; otherwise the reviewed legacy plan approval object below |
| `output` | New absolute handoff path under an operator-owned mode-`0700` directory |

> [!WARNING]
> `make bootstrap-tailnet` uses live SSH and a live enrollment key and changes the guest firewall. Run it only with authorization for the exact node and inside the approved exclusive window.

Unknown fields, ambiguous nodes, unsafe files and missing pins refuse before remote writes. Do not invent a management address or reuse a stale cleanup manifest. Create a short-lived one-node enrollment key separately; do not put it in Git, SOPS, inventory, a Make argument or shell history:

```bash
IFS= read -r -s TAILSCALE_AUTH_KEY </dev/tty
export TAILSCALE_AUTH_KEY
make bootstrap-tailnet ANSIBLE_LIMIT=<exact-inventory-alias> \
  TAILNET_BOOTSTRAP_CONFIG="$HOME/.config/vpn-provision/bootstrap-tailnet.json"
unset TAILSCALE_AUTH_KEY
```

If the Tailnet uses Tailnet Lock, an unsigned key leaves the node locked out and the Tailnet proof fails. On a device with a trusted signing key, run `tailscale lock sign file:<private-key-file>` and use the printed value as `TAILSCALE_AUTH_KEY`.

The controller validates inputs and public-path readiness, installs pinned inert components through the dedicated bootstrap playbook, then sends the key only on strict SSH stdin. Ansible never receives the key. The guest creates a random mode-`0600` auth file under `/run/vpn-tailnet-management`, uses `--auth-key=file:`, and removes and fsyncs it after login. Bootstrap never changes provider firewall policy or Tailnet ACLs.

Ansible installation permits three initial connection attempts to the same pinned endpoint, as SSH recovery installation does. Remote commands and enrollment RPCs are not replayed by this transport setting.

Before changing access, the guest verifies both the enabled early boot firewall recovery unit and the late recovery worker, then arms one durable generation-, target-, nonce- and snapshot-bound transaction. Its 300-second lease uses monotonic time and boot identity; reboot cannot extend it. The minimal guest firewall preserves exact approved public SSH sources, allows exact `tailscale0` sources on the same port and opens no VPN listeners. Foreign firewall ownership or pending network transactions refuse without flushing unrelated policy. The exact four empty daemon tables (`ip/ip6 filter/nat`) may remain as inert baseline objects; any chains, rules, sets, maps or extra attributes disqualify that exception. Their original state is included in apply and rollback.

An Ubuntu image can report `ufw.service` as `active (exited)` while UFW is disabled. Bootstrap accepts this wrapper only when its root-owned configuration matches the verified package template, contains exactly one `ENABLED=no` setting, and `ufw status` reports inactive. The loaded unit must match the package after path resolution, have no overrides, diversions or pending reload, and pass package integrity and safe helper-file checks. It leaves that unit unchanged. Active UFW, modified configuration and other active firewall services still refuse; kernel rule ownership checks remain mandatory.

After login, fresh public and Tailnet SSH and SFTP connections must verify the same original host key and real socket addresses. Local status alone cannot confirm. A durable confirmation prevents later recovery from logging out the node and records the confirmed Tailnet node ID and addresses. The private handoff contains the observed socket contexts and binding, not the auth key or a VPN acceptance result. If output publication fails after confirmation, inspect status and rerun with the same binding and a new output path, without an enrollment key; do not log out a committed identity.

## Recovery and ordinary deployment

The tracked configuration has an empty SSH source list. With Tailnet
management enabled, supply exact addresses from the confirmed private
handoff. For a direct Ansible run, supply the same approved addresses as
`tailnet_management.approved_sources` in a private extra-vars file.

A persistent worker rolls back an expired unconfirmed transaction. At boot, the early worker restores firewall files and effective policy before nftables, networking and `ssh.socket`, without calling tailscaled. The late worker runs after tailscaled and gates only `ssh.service`, completing owned-identity logout and firewall service reconciliation. A socket may listen after early recovery, but sshd cannot serve/authenticate connections until late recovery succeeds. This separation avoids the socket/basic-target/daemon dependency cycle.

Both workers share the same private lock and durable rollback decision. Interrupted restoration is replayable; confirmation refuses once rollback begins. Corrupt or foreign state remains for diagnosis. Pinned inert packages may remain after rollback, but the access-changing runtime policy is restored.

After `TAILNET_HANDOFFS` renders the inventory, `ansible_host` is the node's Tailnet address. `make deploy` reads the host-key pin from its SSH contexts, but plain `make verify` and `make security-verify` check `~/.ssh/known_hosts`, which has no entry for that address, so they fail with `Host key verification failed`. Point SSH at the node's verified pin file instead, keeping strict checking: export `ANSIBLE_SSH_ARGS` with the `ansible.cfg` defaults plus `-o StrictHostKeyChecking=yes -o UserKnownHostsFile=<pin file> -o HostKeyAlias=<inventory alias> -o IdentitiesOnly=yes`. Run one alias per invocation, because the alias differs per node. The Tailnet path also keeps management working after the operator's public address changes; the public SSH source and any provider API allowlist need that new address separately.

### Disposable staging recovery exercises

> [!WARNING]
> Both recovery verbs use live SSH, a one-use enrollment key and a real reboot or `SIGKILL` of a worker. They accept only disposable `ci-staging-*` nodes. Never aim them at production.

Do not approximate controller loss by interrupting `make bootstrap-tailnet`: its normal cancellation path requests an explicit rollback. After the cleanup manifest and SSH recovery foundation exist, exercise the two autonomous paths through their fixed staging-only verbs when recovery behavior is being tested. These are optional fault-injection exercises for ordinary protocol acceptance; bootstrap does not require their evidence. Each selected exercise consumes a different one-use enrollment key and runs before positive bootstrap:

```bash
IFS= read -r -s TAILSCALE_AUTH_KEY </dev/tty
export TAILSCALE_AUTH_KEY
make staging-tailnet-controller-loss-test ANSIBLE_LIMIT=<exact-inventory-alias> \
  TAILNET_RECOVERY_CONFIG="$HOME/.config/vpn-provision/controller-loss.json"
unset TAILSCALE_AUTH_KEY

IFS= read -r -s TAILSCALE_AUTH_KEY </dev/tty
export TAILSCALE_AUTH_KEY
make staging-tailnet-reboot-recovery-test ANSIBLE_LIMIT=<exact-inventory-alias> \
  TAILNET_RECOVERY_CONFIG="$HOME/.config/vpn-provision/reboot-recovery.json"
unset TAILSCALE_AUTH_KEY
```

Each owner-controlled mode-`0600` config has exactly `schema_version: 2`, an absolute `bootstrap_config` path, and new absolute `evidence` and `diagnostic` paths beneath owner-controlled mode-`0700` directories. The referenced bootstrap config uses the same contract as positive bootstrap, but its handoff output must still be absent and must differ from both recovery outputs; the two recovery outputs must also differ from each other. Recovery exercises accept only `ci-staging-*` with current cleanup ownership; production is categorically refused.

Schema 2 replaces schema 1: add a fresh, absent `diagnostic` path before the next recovery run. Schema-1 files are rejected before SSH or guest changes; there is no compatibility fallback because an unrecorded reboot failure is the defect this contract closes.

The controller-loss verb obtains a durable pending enrollment in a dedicated worker, kills that worker with `SIGKILL`, waits through the guest lease and requires a fresh successful recovery invocation. A private ownership pipe also terminates the paused worker if its parent controller disappears. The reboot verb kills the worker, initiates a real reboot over pinned public SSH, requires a changed boot identity and current-boot success from both recovery units. Both require final idle state plus fresh public SSH and SFTP and the strict preinstall probe. They never call confirmation or explicit rollback. Success evidence is atomically published mode `0600` and contains only hashes and categorical verdicts; it excludes addresses, raw nonces/capabilities, keys, provider state and remote output. A categorical best-effort audit record follows successful publication. A reboot failure after public SSH is observed down may publish the separate `diagnostic` artifact with `status: incomplete` and only categorical reboot-request, SSH down/up, recovery-status and unit-proof stages. It contains no addresses, exception text or remote output, is not success evidence, and does not emit the passed audit record. Any ambiguous result retains private and guest evidence for diagnosis and publishes no success artifact.

After bootstrap, render the exact node with `TAILNET_HANDOFFS=<private-bootstrap-handoff-path> make inventory`. For multiple hosts, supply one absolute handoff path or `-` per `HOSTS` entry. The renderer reads each mode-0600 handoff without following the final path, validates its confirmation digest and public/Tailnet socket contexts, binds it to the exact Terraform alias, public address and SSH port, and derives the management address whose IPv4 or IPv6 path was actually confirmed. It keeps Terraform's public service address separate. The handoff itself is not the deploy input schema. Keep the separate `DEPLOY_PROMOTION_CONFIG_FILE` and fresh private `DEPLOY_SSH_BASELINE_FAILURE_RECEIPTS_FILE` required by [deploy.md](deploy.md); bootstrap does not satisfy protocol proof. Both `make dry-run` and `make deploy` reject enrollment keys and require the existing dual paths. The ordinary Tailnet role verifies installed state only; it never installs or enrolls implicitly. Before convergence, it requires a confirmed guest receipt matching the inventory alias, public address, SSH port, approved controller sources and current Tailnet node identity. A missing or mismatched receipt refuses without host writes. Previously enrolled nodes without this receipt require an explicit bootstrap decision within the authorized scope; ordinary deployment cannot manufacture or bypass it. Do not repeat an approval already covering that exact node and bootstrap action.

## Fail-closed postconditions

Fresh enrollment must leave all of these true:

- backend state is `Running` with DNS, route, exit-node, route advertisement, shields-up, Tailscale SSH and automatic netfilter management disabled;
- both canonical Tailnet address families are present;
- `/etc/resolv.conf`, the canonical default-route JSON and full `sshd -G` policy are byte-identical to their pre-enrollment snapshots;
- the nftables ruleset has no Tailscale-owned `ts-*` chain or jump.

A failed postcondition logs out a newly enrolled node and verifies the same snapshots and absence of Tailscale-owned netfilter state. An already-running node with different managed preferences is refused without mutation.

## What still requires live proof

Molecule exercises configuration, credential cleanup, exact flags and idempotence with a synthetic CLI and nftables fixture. It does not prove the Tailnet control plane, ACL enforcement, a fresh pinned SSH connection, stable host identity, direct emergency access, resolver/routing behavior on a VPS, or unchanged VPN paths. Validate the relevant live claims in the authorized isolated staging run and, for a fleet rollout, its authorized serial window. Use [acceptance scope and completion](deploy.md#acceptance-scope-and-completion) to distinguish baseline protocol proof from additional drills. Do not remove public recovery access on the strength of source or container tests.

An offline boot inspection on the pre-rollout P0 node found no Tailscale binary, service, recovery unit or state. That is a clean missing-foundation boundary, not a daemon boot failure: rebooting alone cannot create this management path. Installation and enrollment must use the canonical one-node bootstrap flow above; do not install ad hoc through the provider console.

The package defaults pin the first-install Tailscale stable version `1.104.4` and the official repository key digest. After enrollment the node updates Tailscale itself from that signed repository: automatic update is on for every node, and the role does not hold the installed version. The role does not set that preference; `tailscale debug prefs` shows it as `AutoUpdate`. Updating either pin requires reviewing the official stable package repository, focused controller tests, the role's Molecule scenario, full CI and fresh staging proof before production use.

The role writes the systemd drop-in `tailscaled.service.d/ripdpi-no-logs.conf` with `TS_NO_LOGS_NO_SUPPORT=true`, so tailscaled does not upload client logs to the vendor. Bootstrap writes it before the first daemon start. On an enrolled node the role does not restart tailscaled, so the setting applies at the next daemon start, for example the reboot in `make os-maintenance`; `systemctl show -p Environment tailscaled.service` shows the loaded value.

Ordinary Tailnet role execution removes `/etc/apt/preferences.d/tailscale`. Earlier bootstraps wrote an exact priority-1001 pin there, which made apt propose a downgrade after the daemon updated itself. A node can thus run a later stable version than the first-install pin; record the running version from `tailscale version` when you need it as evidence.


## Existing managed firewall bootstrap

For an inaccessible disposable node, prefer guarded cleanup and fresh provisioning with positive bootstrap. Console/GRUB recovery is an explicitly selected emergency exception when preserving that node is required, with its own exact authorization; it is not a prerequisite for ordinary acceptance.

The credential-free `make render-console-bootstrap` renders a private command; it never executes it or changes provider policy. Its mode-0600 request contains `schema_version: 1`, absolute `bootstrap_config`, exact `hostname`, verified `root_filesystem_uuid`, absolute UNIX `expires_at` no more than 900 seconds away, and a new absolute `output` under a mode-0700 directory. Console/GRUB execution requires separate emergency authorization. Shared systemd directories remain 0755; application state stays private in RAM. Ordinary reboot removes that state. Expiry validates all nonce rules before one atomic deletion and shares the RAM coordination lock with policy replacement.

Use `make inspect-tailnet-bootstrap ANSIBLE_LIMIT=<exact-alias> TAILNET_BOOTSTRAP_CONFIG=<private-config>` to inspect the exact managed legacy policy through pinned public SSH. The config's new `output` receives the private plan instead of a handoff. Review the main-file hash, original rules, candidate rules and preserved VPN listeners. Set `policy_approval` in a fresh bootstrap config to `{"schema_version":1,"decision":"approve-managed-legacy-v1", "plan_sha256":"<reviewed-plan-digest>"}` and select a distinct handoff output. Only the pre-Tailnet managed layout is supported. Foreign objects, includes, arbitrary runtime drift and changed approval digests refuse.

The existing durable enrollment transaction adopts that candidate; this is not a second firewall transaction. Recovery generation v4 and firewall snapshot schema 2 distinguish observed console ingress from the original durable policy. Rollback always retires console ingress and restores the original files, rules and service state. It does not replay an emergency rule even before expiry. Enrollment still requires real public and Tailnet SSH/SFTP proof. A console lease must retain the complete 300-second transaction budget plus 60 seconds; installation is separately bounded by the remaining lease. Provider firewall retirement stays in the invoking operator's Terraform lifecycle.

The approval digest uses `review_digest()` projection version 1, not a raw JSON file hash: it binds every effective policy object, file hash and service state, while ignoring only the complete object-free daemon quartet and replacing replay text with its validated semantic policy digest. Package startup may add that quartet; a partial quartet or any object in it still refuses.

Generation-v3 or unknown installed Tailnet bundles refuse before replacement. This bootstrap establishes first enrollment on nodes without a prior Tailnet identity; it does not overwrite a pending or confirmed older transaction. The existing SSH recovery foundation has an independent source digest.

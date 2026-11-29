# role: baseline — every host starts here

## Design decisions

Unused SMB/NFS server, TIPC, software RDMA, Ceph, NVMe target and GUE modules
have fixed blacklist and install-denial rules. Admission refuses loaded or
built-in modules before mutation; it never unloads them. A policy digest is
acknowledged only after all existing initramfs images contain the exact policy
bytes. Native extraction uses a private guest directory and removes its data.
Interrupted updates retry even when the policy file is unchanged. Native
modprobe verification, not file presence, proves effective denial. Containers
without kernel metadata verify policy only; they do not prove host admission.
The ksmbd and nfsd denial aliases take precedence over their nonempty soft dependencies,
which bypass an install-only denial (ksmbd in Ubuntu kmod 31, nfsd in Debian 13 kmod 34).

The observer dashboard intent uses the existing recoverable SSH baseline, with
canonical algorithms, no agent or remote forwarding, and one local destination
at 127.0.0.1:13001. It does not run VPN baseline roles on the observer. Unknown
SSH directives still refuse. Hardware-only IPMI and firmware packages are absent
on VPS nodes. The declared transport profiles do not need MPTCP.


**Hybrid SSH agreement has a recoverable upgrade path** — managed policy
prefers `sntrup761x25519-sha512@openssh.com`, supported by the OpenSSH 9.x
baseline, with Curve25519 fallback. Finite-field DH is not offered. ML-KEM
needs a separate minimum-version qualification before it can enter this exact
allowlist. The planner accepts the exact previous managed list only as an
upgrade source, retains its bytes for rollback, and requires the current list
for every candidate and effective context. Custom or partial lists still refuse.

**Site staging retains accepted AWG forwarding** — the site-only defer flag reads the existing exact IPv4/IPv6 forwarding fragment before mutation. The bounded no-follow reader requires root ownership and non-writable ancestry. A selected AWG consumer reconciles desired forwarding only after its lifecycle completes. Failed protected staging and tagged runs that omit AWG keep accepted forwarding. Standalone baseline remains desired-authoritative; no kernel transaction is added.

Connection tracking has an explicit budget: `baseline_conntrack_max` (131072, with a quarter as many hash buckets) and the two UDP timeouts. The kernel default follows memory size and left the 1 GiB NAT node with 7680 entries. The keys exist only while `nf_conntrack` is loaded, so they are optional (`-`) lines; the role loads the module before the sysctl helper runs and `/etc/modules-load.d/vpn-conntrack.conf` loads it before `systemd-sysctl` at boot. A container has no module to load and skips that task. `fs.file-max` is twice the largest unit `LimitNOFILE`.

UDP receive/send socket ceilings are integer role inputs bounded from 1 MiB to 64 MiB before host mutation. Their optional performance application uses the existing per-setting exception boundary; it cannot mask mandatory hardening failure and does not demonstrate QUIC congestion behavior.

The bounded Molecule sysctl diagnostic assigns successful replay status only
after the real replay completes; failure categories contain no setting values.

**Explicit restricted account admission** — `baseline_ssh_extra_allowed_users` adds reviewed accounts to AllowUsers through the recoverable controller. The intent has only the exact six-option Match User restriction grammar. The guest planner places this suffix at the end of sshd_config, leaving the include fragment global-only; OpenSSH Match all does not restore global directive context. Native context output must prove all restrictions. Arbitrary Match blocks remain rejected.


**Admin `authorized_keys` is exclusive and list-driven** — `admin_ssh_public_keys` (rendered into the inventory from the provider tfvars, the same list cloud-init writes) is the whole truth for `ansible_user`'s file: a built-in `copy` of the whole list (atomic, no collection dependency) revokes any key not listed, and the role checks each key with OpenSSH before any host changes, including in check mode. Nothing else may write that file; the restricted evidence account of `real-vps-awg-nat` is a different user. Molecule verify converges with two keys, then one, to prove add and revoke.

**Resolver transitions preserve DNS first** — ordinary profiles retain the resolved stub. DNS-Morph migrates only known stub symlinks to a verified upstream resolver before disabling the stub; custom stub files or absent upstreams fail before mutation. The restart happens before dependent listeners converge.

**Host lookups use strict DNS over TLS** — when systemd-resolved exists, `resolver.yml` installs `vpn-dns-over-tls.conf` (`DNS=` with certificate names, `Domains=~.` so global servers win over DHCP per-link servers, `DNSOverTLS=yes`, `LLMNR=no`, `MulticastDNS=no`). A changed drop-in restarts resolved through the same transition task regardless of stub deferral, then one `resolvectl query` proves the encrypted path; a failed proof withdraws the drop-in, restarts and fails with `encrypted-resolver-unavailable` instead of falling back to plaintext. Under DNS-Morph the host symlink bypasses resolved, so host lookups there stay plaintext to the pinned servers; recipient-side resolution is the transport-egress role's own contract.

Managed stub migration retains its exact original target in a private root-owned
record. A separate pending-apply marker precedes configuration publication, so
an interrupted enable retries the restart without restarting on every converge.
Site baseline defers restoration until DNS-Morph retirement releases port 53.
Only retained managed symlinks are restored; custom resolver replacement refuses
without overwrite. Legacy migrations without a retained original target cannot
be safely inferred from an upstream symlink and need explicit reconciliation.

**Forwarding has one owner** — `tasks/forwarding.yml` removes the retired split-hop fragment and publishes priority-91 IPv4 forwarding for AWG, split-hop egress or the egress node's Tailnet SSH relay, with IPv6 only for AWG. Direct split-hop convergence reuses this entry point and explicitly passes `baseline_forwarding_split_hop_egress_active`; the egress playbook passes `baseline_forwarding_tailnet_ssh_relay_active` only after its pre_tasks admitted the relay contract; an active role requires forwarding even when the site-selection toggle is false. Without an active caller or enabled routing profile, baseline removes the override.

For SSH recovery helper or unit changes, inspect the [bundle and controller consumers](../../../scripts/DESIGN-NOTES.md#ssh-recovery--install-sshd-recoverypy-make-install-ssh-recovery).

**Sets ground state, not policy** — installs sysctl baseline, time sync
(`systemd-timesyncd`), OpenSSH prerequisites, and IP-forwarding sysctl for enabled AWG and split-hop egress workloads. The controller-owned second site play publishes SSH
policy only after the VPN stack converges. Doesn't open ports or install
Xray/nginx; other roles layer on top.

**Service addresses are guest `/32`s** — each `vpn_service_addresses` entry gets a `vpn-service-address-<address>-<interface>.service` oneshot that adds the exact `/32` to the default IPv4 interface; convergence restarts it when the address drifted away and refuses when the provider address is still absent. An obsolete unit is stopped (its `ExecStop` removes only its own `/32`, through the honeypot role's exact-address helper) and deleted. Listeners bind wildcards, so no service restarts. The primary IPv4 is never a service address.

**No reboots from this role** — reboots belong to `playbooks/os-maintenance.yml`,
which checks `/var/run/reboot-required` and reboots one host at a time.
A reboot mid-deploy would burn idempotency.

**SSH policy lives in `security_controls`** — the role still owns the drop-in,
but operator posture knobs live under `security_controls.ssh_*`, not `vpn.*`.

**One SSH transaction timeout ceiling** — the installed request adapter uses
the transaction engine's maximum. The controller's promotion proof budget can
consume that full interval; a narrower adapter bound refuses otherwise valid
check-mode and deploy requests before the engine sees them.

**Baseline failure diagnostics stay controller-private** — deploy passes one
fresh persistent receipt path and its frozen parent identity through the
private transaction variables. The localhost controller validates them before
SSH and writes only an allowlisted
category after a handled failure; this role keeps the command `no_log` and
never registers, renders, or debugs receipt contents. Check mode passes null,
success writes nothing, and the receipt cannot authorize confirmation.

**No host-firmware daemon on VPS guests** — cloud nodes cannot flash their
hypervisor firmware. Baseline removes `fwupd` instead of leaving an irrelevant
daemon able to degrade systemd after a partial package update.

**Unused distribution services are purged, storage and provider agents are
not** — `modemmanager`, `apport`, `open-vm-tools` and `snapd` have no role on
a node. `open-iscsi` and `multipath-tools` stay because removal rebuilds the
initramfs and the storage path differs by provider; `acpid` and the KVM
provider agents stay because providers use them for shutdown and console
functions. The purge also removes the `ubuntu-server` metapackages.

**BPF JIT hardening follows the kernel control** — `net.core.bpf_jit_harden`
exists only in the initial network namespace, so it is mandatory on a node
and not rendered in a container. `kernel.kexec_load_disabled` is not
namespaced: a privileged Molecule run sets it on the container host until
that host restarts.

**Root password is locked** — a provider can create a node with a usable root
password. SSH never accepts it, but the provider console does, so baseline
locks it. A node that has lost management access is recreated.

**Legacy SSH ownership migration is a separate transaction** — the opt-in
recovery installer does not import baseline or edit SSH configuration. Its
planner preserves full effective policy for known 10/20/50 layouts; the durable
helper restores unconfirmed changes. Never use a full baseline converge as
ownership-only migration. On a fresh Debian node, run the explicit
`migrate-ssh-ownership` controller after dual-path bootstrap and before the
first ordinary dry-run. It requires strict public and Tailnet SSH/SFTP proof
and the installed recovery generation. Local tests are not staging acceptance.

**Optional FQ/BBR cannot mask mandatory hardening failures** — only queue
discipline and congestion-control keys use the per-setting optional prefix.
The ordered helper retains
the standard directory/file precedence and applies marked optional settings
separately because the supported procps release still returns a failing status
for them. Every mandatory segment retains its normal nonzero failure, including
when optional congestion tuning and a mandatory setting fail together.

## What's done well

- **Sysctl convergence self-heals after interrupted plays** — the role reapplies `/etc/sysctl.d` on every converge, so a play that failed after writing a file but before handlers ran cannot leave runtime values stale indefinitely.

- **Single source for sysctl** — `templates/sysctl-vpn.conf.j2` consolidates
  kernel tunables (`net.ipv4.tcp_fastopen`, `tcp_bbr`, UDP buffer sizes, etc).
  Loaded at priority 90 so cloud-init defaults can't override.
- **Forwarding is isolated from hardening** — `90-vpn.conf` keeps forwarding
  disabled; `91-vpn-forward.conf` is the only place that enables IPv4/IPv6
  forwarding for AWG and IPv4 forwarding for split-hop egress.
- **Time sync via `systemd-timesyncd`** — installed and enabled. REALITY breaks
  if clocks drift > 90 s; `verify.yml` asserts sync state.
- **SSH hardening via a recoverable transaction** —
  `templates/sshd_config.d-hardening.conf.j2` is rendered by Ansible, while the
  exact-node controller publishes it with durable rollback and fresh transport
  proof after the VPN stack converges.
- **SSH algorithms are pinned as runtime policy** — the controller accepts only
  provider defaults or the exact managed Ciphers, MACs, and KexAlgorithms
  allowlists, validating global and requested contextual effective policy.
- **SFTP is internal and managed once** — the packaged `Subsystem sftp` line is
  commented before the drop-in declares `internal-sftp`, avoiding duplicate
  Subsystem directives on Debian/Ubuntu while preserving Ansible file transfer.
- **Moduli pruning is optional and idempotent** — when
  `security_controls.ssh_prune_moduli` is true, `/etc/ssh/moduli` is pruned to
  groups with field 5 >= 3071, with `/etc/ssh/moduli.prev` as local backup.
- **IP forwarding is conditional** — enabled for AWG, split-hop egress or the Tailnet SSH relay; the override is removed when all are disabled. Avoids forwarding on P0-only nodes.

## Pitfalls

- Ubuntu Molecule consumers use one immutable digest from the repository-owned,
  security-gated publication. Refresh every consumer and pin regression together;
  never waive fixable HIGH or CRITICAL image findings.

- **Congestion tuning is optional, hardening is mandatory** — only `net.core.default_qdisc` and `net.ipv4.tcp_congestion_control` are marked optional in the role policy. Network namespaces may omit the global qdisc setting; unsupported FQ/BBR cannot conceal any later mandatory security-setting failure. Supported settings still apply in policy order.

- **Shadowed root-login declarations need policy proof** — ownership migration
  may comment one main `PermitRootLogin yes` or `prohibit-password` (newer
  Debian 13 provider images) after the canonical Include only
  with bootstrap root denial and real global/contextual `permitrootlogin no`.
  Never accept an unshadowed line or edit it directly on the host.

- **Activation must not invalidate its own recovery proof** — run one fresh
  recovery execution outside the transaction lock, then fence its result after
  reacquiring the lock. Cached success or busy status alone is never readiness.
- **Readiness can overlap periodic recovery** — wait within the existing
  30-second budget for the observed invocation to complete successfully.
  Invocation, generation, and boot changes refuse; never start or restart
  a worker to replace a failed result.
  Apply activation observes an in-flight worker before requesting its one
  fresh execution. Waiting and fresh proof share the same deadline; only
  completed success or the existing exit-75 contention category permits that
  request, and the requested execution must still finish with exit zero.
- **Does not install `chrony` or `unattended-upgrades`** — time sync is
  `systemd-timesyncd` (distro default on Debian 13/Ubuntu 24.04). Unattended
  upgrades are not configured by this role; operators add them separately.
- **DNS-Morph needs port 53** — only this optional workload disables the resolved stub after its resolver migration has passed; ordinary hosts retain the stub.
- **Fresh Debian check mode has no timesync unit yet** — apt plans its
  installation, but cannot create the unit during a dry run. Require that
  package change before deferring service activation; real convergence always
  starts and enables the service.
- **Cloud-init still creates the admin user first** — baseline hardens sshd
  after the first connection succeeds. Don't remove the cloud-init admin-user
  path unless another first-boot access path replaces it.
- **`RequiredRSASize` is opt-in** — default `security_controls.ssh_required_rsa_size`
  is `0` so older OpenSSH versions never see an unsupported directive.
- **Hostname change requires re-running cloud-init handlers** — don't
  change `ansible_hostname` mid-deploy.
- **Firmware belongs to the provider** — do not reinstall `fwupd` on these VPS
  nodes to silence a failed unit; remove it and clear the obsolete failure.

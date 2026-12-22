# 0036 — The real-VPS AWG/NAT evidence lane is removed

> **Status:** Current · **Type:** decision · **Tier:** —

Status: Accepted — 2026-12-22

## Context

The recurring real-VPS AWG/NAT lane was about 13,900 lines: a research-tier role, a provisioning playbook, five Python programs, two shell launchers, a systemd timer, a manual GitHub workflow, an evidence schema, two how-to pages and their tests. It needed three hosts, a dedicated key set and a signed acceptance message from the RIPDPI client.

The repository and GitHub hold no evidence that the lane ever completed a run:

- The workflow has three GitHub runs, dated 16, 17 and 21 July 2026. All three were cancelled, and no runner is registered for its label.
- Commit `4ab2d0e9` made a signed client acceptance mandatory on 7 September 2026. Its pull request states that it supplies offline source behavior only, with no signer, no client artifact and no observed recurring run. The signer was never added to this repository.
- The owner cancelled the live acceptance task `TST-1786299293097217` on 6 September 2026. Its closing record, in `openspec/changes/archive/` at `1b55dc26b65c`, says that the unperformed acceptance is cancelled, not passed.
- No receipt, evidence manifest or status page in the repository records a result. [The deployment status](../reference/deployment-status.md) records AmneziaWG checks from the cloud liveness sentinel instead.

The operator kit under `secrets/local/` was not inspected for this decision. A `PASS` manifest there would be the only known evidence against it.

## Decision

- **Remove the lane.** The role, playbooks, runner, server, echo and rotation programs, launchers, units, workflow, schema, Make target `awg-evidence-provision`, `AWG_EVIDENCE_MODES` inventory input, `awg-evidence*` listener roles, how-to pages and tests are deleted.
- **Keep the offline AWG toolchain.** The `liveness-sentinel` role and the disposable liveness executor build their client from it. The installer is now `scripts/install-awg-client-tools.py` and the bundle builder is `scripts/build-awg-source-bundle.sh`. The source commits and the executor package list moved from the role to `ansible/roles/liveness-sentinel/files/runtime-pins.json`, with the same values.
- **Keep the names on the hosts.** The toolchain stays under `/opt/ripdpi-real-vps-awg-nat/toolchains`, the lock under `/run/lock/ripdpi-real-vps-awg-nat`, and the installed copy keeps the name `install-real-vps-awg-client-tools`. Installed sentinels verify the toolchain at that path, so a rename would need a rebuild on each of them and would bring no benefit.
- **Keep the secrets contract for now.** `real_vps_awg_nat_secrets` stays in the secrets schema and the example. An operator document can still contain that block, and it must lose the block before the schema can refuse it. [The backlog](../backlog.md) holds that step.
- **Refuse every self-hosted runner.** The repository test that allowed this one workflow now allows none.

## Consequences

Coverage that no longer has code:

- A server restart, a preshared-key change with rejection of the old key, and a rollback, all observed by a client on another host through a real provider network.
- Growth of the peer and NAT counters on a real VPS, matched to exact TCP and UDP echo payloads.
- A scheduled proof that binds these results to an exact source commit.

These checks still cover AmneziaWG:

- The protocol-liveness sentinel builds a real `amneziawg-go` client, requires a fresh handshake and moves traffic and DNS through the tunnel of a deployed node. See [protocol liveness](../reference/protocol-liveness.md).
- The native lanes run real daemons, TUN devices and nftables in an isolated Linux root: activation and rollback, device binding, dual-stack forwarding, and encrypted two-instance traffic with revocation. See [testing](../reference/testing.md).
- The `amneziawg` role has a Molecule scenario, and the source candidate lab tests reconnects between source versions.

None of them changes a key on a live VPS and then proves from outside that the old key fails. If that proof becomes necessary, add a small check to the liveness sentinel instead of restoring the lane.

The last commit that holds the lane is `a1ed34301e620a028ef3d60de17c6ff6ec4539bc`.

## Manual cleanup of a provisioned host

Do this only on a host where the lane was installed. First look for its units:

```bash
systemctl list-unit-files 'ripdpi-real-vps-awg-nat*' 'awg-quick@awg-evidence0*'
```

No output means that no unit is installed. Otherwise, as root:

1. Disable and stop each listed unit. On the sentinel this is the timer and then the service. On the server it is `awg-quick@awg-evidence0.service` and then the firewall service. On the echo host it is the echo service and then the firewall service.
2. Remove the matching unit files from `/etc/systemd/system/`, the `ripdpi-real-vps-awg-nat-*.conf` drop-ins from `/etc/systemd/system/nftables.service.d/`, `/usr/lib/tmpfiles.d/ripdpi-real-vps-awg-nat.conf` and the `ripdpi-real-vps-awg-nat-*.nft` files from `/etc/nftables.d/`. Run `systemctl daemon-reload`.
3. Run `nft list tables` and delete only the evidence tables that the removed `.nft` files declared.
4. On the server, remove `/etc/sudoers.d/ripdpi-real-vps-awg-nat`, the user `ripdpi-awg-evidence`, `/etc/amneziawg/awg-evidence0.conf`, `/opt/ripdpi-real-vps-awg-nat-server` and `/var/lib/ripdpi-real-vps-awg-nat-server`. Do not touch the production `awg*` interfaces.
5. Remove `/etc/ripdpi/awg-evidence`, the `/etc/ripdpi/real-vps-awg-*` files, `/var/lib/ripdpi-real-vps-awg-nat` and the `ripdpi-real-vps-awg-nat*` entries in `/usr/local/libexec/`.
6. Keep `/opt/ripdpi-real-vps-awg-nat/toolchains` if the host is a liveness sentinel. Otherwise remove `/opt/ripdpi-real-vps-awg-nat`.
7. In the private inputs, remove the `awg-evidence*` entries from the provider listeners, the `awg-evidence0` entry from `firewall_forward_interface_contract` and `AWG_EVIDENCE_MODES`. Render the inventory again, because the device commands now refuse the variable `real_vps_awg_nat_mode`. Then deploy the ordinary firewall.

Recreating a disposable node replaces steps 1 to 6 for that node.

## Alternatives considered

- **Keep the lane and reduce it.** Rejected: a smaller lane would still need the missing signer, a persistent external host and an owner who runs it.
- **Remove only the workflow.** Rejected: the local timer path has no recorded run either.

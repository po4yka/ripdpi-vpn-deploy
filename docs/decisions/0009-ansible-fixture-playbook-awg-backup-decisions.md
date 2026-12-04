# 0009 — Ansible fixture, playbook, AmneziaWG and backup decisions

> **Status:** Current · **Type:** decision · **Tier:** CORE

Status: Accepted — 2026-12-04

## Context

This record covers the full-stack Molecule fixtures under `ansible/molecule/`, the playbooks under `ansible/playbooks/`, the role tier manifest `ansible/role-tiers.yml`, and the `amneziawg` and `backup` roles. Both roles are CORE in [the tiering decision](0002-role-and-doc-tiering.md) and in `ansible/role-tiers.yml`, and `site.yml` is the canonical deploy playbook, so this record uses the CORE tier.

Before this record, the decisions below existed only as source comments. The repository comment ban removed those comments. The code that they explained remains. Decisions that [ansible/CLAUDE.md](../../ansible/CLAUDE.md), a role `CLAUDE.md`, a how-to page or another decision record already records are not repeated here, nor are those that the code states in full, such as an assert's own failure message.

## Decision

### Full-stack Molecule fixtures

#### Docker full-stack scenarios skip only the SSH transaction phase

Both Docker full-stack scenarios set `ANSIBLE_SKIP_TAGS=ssh-transaction` at scenario level and run only the controller-owned convergence phase of `site.yml`. Their converge entrypoint first imports `controller-converge-adapter.yml`. That play asserts exactly one `community.docker.docker` target inside a Molecule scenario, then sets `ssh_transaction_controller_managed`. The last play of `site.yml`, which publishes and proves the baseline SSH transaction, carries the `ssh-transaction` tag for this skip only.

Reason: the SSH transaction proves the real public and management SSH transports. A Docker-connection fixture cannot supply them. Controller transaction tests and the mandatory staging and live acceptance path cover that phase. The single-target assertion keeps the fixture from converging any other host. The skip stays in the scenario environment, so `site.yml` never makes the transaction optional.

Applies to: `ansible/molecule/controller-converge-adapter.yml`, `ansible/molecule/full-stack/molecule.yml`, `ansible/molecule/full-stack-published/molecule.yml`, `ansible/playbooks/site.yml`.

#### Full-stack scope, disabled roles, collection source and environment

The `full-stack` scenario runs `site.yml` in one privileged Debian 13 container. It tests role order and the interactions between baseline, firewall, Xray, Hysteria, nginx-xhttp and the optional defensive roles. It disables `amneziawg`, `warp-outbound` and `backup`. It declares no Galaxy dependency block. Its inventory sets `env: staging`.

Reason: one container per pull request costs less than a cloud sub-account and still finds cross-role order faults that per-role scenarios miss. The WARP installer expects systemd-networkd and real DNS and does not survive container teardown. restic against a local repository adds noise, and the backup role has its own restore scenario. AmneziaWG has its own scenario with synthetic sources (see `ansible/roles/amneziawg/CLAUDE.md`). Collections come from the repository-root `requirements.yml`, which the operator or CI installs before Molecule runs; a Galaxy block in the scenario resolves its relative path against the working directory of the caller and breaks. The container is a disposable staging namespace, so it admits qualification and research prerelease pins that production refuses; the prerelease ban stays in force everywhere else.

Applies to: `ansible/molecule/full-stack/molecule.yml`.

#### Listener fixtures match the enabled toggle set exactly

Each scenario carries `terraform_public_listeners_b64_chunks`: the base64 of the compact JSON `public_listeners` Terraform output, in the form that `scripts/render-inventory.sh` injects. The value lists exactly the listeners of the scenario's enabled toggles. `full-stack` lists six listeners, including `xray-fallback` on TCP 2053. `full-stack-published` lists five, because its host scope sets `xray_fallback_port: 0` and so disables the alternate REALITY listener.

Reason: preflight compares the provider listener contract with the enabled listener manifest. A change to a toggle or a port without a new fixture value fails the scenario.

Applies to: `ansible/molecule/full-stack/molecule.yml`, `ansible/molecule/full-stack-published/molecule.yml`.

#### One committed synthetic secrets file with real formats

`ansible/molecule/full-stack/test-secrets.yaml` serves both full-stack scenarios and is committed. Its values are synthetic but have real formats:

- The Xray and Hysteria `linux_amd64_sha256` and `linux_arm64_sha256` fields hold the real checksums of the pinned releases (`xray.version`, `hysteria.version`).
- The `xray.reality_private_key` and `xray.reality_public_key` fields hold an X25519 keypair from `xray x25519` in a disposable container.
- The `nginx_xhttp` certificate is an ECDSA P-256 self-signed certificate with a PKCS#8 key, valid for 10 years from 2026-05-23. The `hysteria` certificate and key fields hold the same certificate and key.

Reason: the values give no real service exposure, so the commit does not break the secrets hard rule, and one file keeps one source of truth for synthetic keys, certificates and checksums. `get_url` must accept the real download; placeholder checksums stopped the role at its integrity gate. Xray refuses malformed REALITY keys. nginx and Hysteria need a certificate that parses, and the stack serves EC certificates. Hysteria2 accepts any ECDSA P-256 certificate at this protocol level, so one certificate serves both. The validity dates tell maintainers when to make a new certificate.

Make new material with these commands. Set `XRAY_VERSION` to the fixture's `xray.version` first.

```sh
docker run --rm "ghcr.io/xtls/xray-core:${XRAY_VERSION}" xray x25519
openssl ecparam -genkey -name prime256v1 -out k.pem
openssl req -new -x509 -days 3650 -key k.pem -out c.pem -subj /CN=vpn.example.com -addext subjectAltName=DNS:vpn.example.com,DNS:www.example.com
openssl pkcs8 -topk8 -in k.pem -nocrypt -out k.pkcs8.pem
```

Applies to: `ansible/molecule/full-stack/test-secrets.yaml`, `ansible/molecule/full-stack-published/molecule.yml`.

### Playbooks

#### The sshd recovery dispatcher is an install-once trust root

`install-sshd-recovery.yml` copies `sshd_bundle.py` to `/usr/local/lib/vpn-sshd/` with `force: false`. Later recovery bundle generations never replace it.

Reason: this fixed bootstrap verifies and dispatches the bundle generations. If a bundle update could replace it, the code under verification could replace its own verifier.

Applies to: `ansible/playbooks/install-sshd-recovery.yml`.

#### Firewall compensation in the protected-site rescue never ends the recovery

In the rescue of the protected-site block, the firewall compensation is its own block with its own rescue. An unreadable consumer owner or a failed restore records `_firewall_rescue_gap` and the recovery continues.

Reason: the egress rollback (`transport-egress` `rollback`) runs after this step. If the rescue stopped at the firewall step, the egress transaction would stay open.

Applies to: `ansible/playbooks/site.yml`.

#### smoke-test is an in-host, zero-body configuration check

`smoke-test.yml` runs on the node. It uses the local Xray and Hysteria clients against the node's own listeners with the first configured client and expects HTTP 204 from a `generate_204` endpoint. It writes test configurations only to tmpfs under `/run/vpn-smoketest`. It does not test AmneziaWG.

Reason: a post-handshake cut lets the handshake and the first TLS record through, so a 204 can still pass, and an in-host check never crosses the filtered path. The result is a weaker signal than liveness. Filtered-path delivery evidence comes from the bulk stage of the node address check (`contract/node-address-check.schema.json`) and the protocol liveness sentinels (`contract/protocol-liveness.schema.json`). A userspace AWG check needs a peer and routing setup that changes the host network, so the watchdog covers the AWG-up case.

Applies to: `ansible/playbooks/smoke-test.yml`.

#### Owned path existence is probed in one remote call

`tasks/present-paths.yml` takes `owned_paths` (absolute paths) and returns `owned_present_paths`: the paths that exist on the host, in the same order. It uses one Python `os.path.lexists` call. Callers loop `file: state=absent` over that result only.

Reason: a `file: state=absent` loop over every owned path costs one remote call per path on every converge and preview. One filter call skips the absent paths. `lexists` counts a dangling symlink as present, so retirement still removes it.

Applies to: `ansible/playbooks/tasks/present-paths.yml` and its callers in the `geodata`, `hysteria`, `nginx-xhttp`, `public-site` and `subscription-host` roles.

### Role tier manifest

#### Host-hardening controls stay out of `toggle_role_map`

`toggle_role_map` maps only the transport and service `enable_*` toggles under `vpn:` to roles. Roles that a `security_controls.*` key gates, for example `intrusion_prevention`, have a tier but no `toggle_role_map` entry.

Reason: host-hardening policy must not take part in transport tiering or in the research and exception profile guard of `scripts/check-deploy-profile.py`. Those roles keep their own opt-in policy.

Applies to: `ansible/role-tiers.yml`, `scripts/check-deploy-profile.py`.

### AmneziaWG role

#### The complete consumer owns unit activation and the AWG firewall

The role has no handlers; the complete retained consumer acceptance reloads and activates units. Admission validates a firewall candidate with the firewall helper's own `Firewall` validator before the consumer records any intent. On a committed retry, `consumer.py` clears the firewall candidate while it restarts inactive accepted units. After a failed apply, only a fully compensated runtime (no runtime journal, no compensation and no revocation) can authorize restoration of the old firewall; an unresolved runtime journal keeps both owners.

Reason: a handler would bypass consumer acceptance. A malformed candidate must refuse before it can become recorded firewall intent, as it does in the firewall helper. A committed retry has already published its firewall, so a repair of an accepted unit must not record a second firewall intent. If the old firewall came back while the runtime is unresolved, the firewall and the running tunnels could disagree.

Applies to: `ansible/roles/amneziawg/handlers/main.yml`, `ansible/roles/amneziawg/files/consumer.py`.

#### `awg-quick.target` exists and wants each converged instance

The role renders `awg-quick.target` with one `Wants=` line for each enabled instance. `systemctl start awg-quick.target` then starts exactly the converged instance set.

Reason: `awg-quick@.service` declares `PartOf=awg-quick.target`. Without the target, every daemon reload reports a dependency that cannot be resolved.

Applies to: `ansible/roles/amneziawg/templates/awg-quick.target.j2`, `ansible/roles/amneziawg/templates/awg-quick@.service.j2`.

#### Two AWG units have specific hardening exceptions

`awg-quick@.service` sets `SystemCallFilter=@system-service` without a `~@privileged` deny. `awg-handshake-exporter.service` sets `LimitCORE=0`.

Reason: `awg-quick` is a `CAP_NET_ADMIN` workload that must program the interface. The exporter runs as root; its core file would keep device socket data on disk.

Applies to: `ansible/roles/amneziawg/templates/awg-quick@.service.j2`, `ansible/roles/amneziawg/templates/awg-handshake-exporter.service.j2`.

#### The handshake exporter withholds peer data and stays readable to node_exporter

`awg-handshake-exporter.py` handles three details:

- A failed `awg show` call raises `CollectionError` with only the exception type name, `from None`.
- A `latest-handshakes` value of 0 counts toward the peer total but never as fresh.
- The metrics file gets mode 0640 before the atomic replace.

Reason: the exception text can quote command output, which can carry peer data, and the exporter publishes only aggregate counts. `awg show` reports 0 for a peer that never completed a handshake. The exporter writes as root into the setgid textfile directory, and node_exporter reads the file through that directory's group.

Applies to: `ansible/roles/amneziawg/files/awg-handshake-exporter.py`.

#### The Go toolchain marker follows a completed extraction

The role writes `.extracted` in the Go toolchain root only after `unarchive` completes, and `unarchive` uses that marker as `creates`.

Reason: an interrupted extraction leaves no marker, so the next converge extracts again instead of trusting a partial toolchain.

Applies to: `ansible/roles/amneziawg/tasks/enable.yml`.

#### The UDP checksum regression fixture forces the zero-checksum cases

The Go regression test computes its expectations independently and builds its packets so that the cases under review occur:

- The test helpers (`zeroReviewSum`, `zeroReviewPseudo`, `zeroReviewRaw`) do not call the production checksum or pseudo-header code. They build the complete pseudo-header and sum network-order words, so the expected values do not come from the implementation under test.
- TCP headers use data offset `0x50` and flags `0x10` (ACK only). Without FIN or PSH, GSO segmentation does not change the flags at a split, so the per-segment checksums stay comparable.
- `zeroReviewPayload` sets a two-byte payload word so that the independently computed checksum is exactly zero. The regression targets the UDP zero-checksum case.
- Before `gsoNoneChecksum`, the test writes the uncomplemented pseudo-header sum into the checksum field, because `CHECKSUM_PARTIAL` holds that value on the emulated kernel path.
- `TestChecksumZeroReviewSplit` uses `zeroAt` -1 (all segments have an ordinary nonzero checksum), 0 (one zero datagram) and 1 (a later zero in a three-segment train with lengths 7, 7 and 3). The odd, short final segment is part of the case.

Applies to: `ansible/roles/amneziawg/files/awg_checksum_regression_test.go`.

### Backup role

#### restic gets explicit writable paths under the sandbox

`vpn-backup.service` sets `RESTIC_CACHE_DIR=/var/lib/vpn-backup/cache`. The read-only `vpn-backup-restore-drill.service` keeps `ReadWritePaths` on `restic_repo_dir` and `/var/backups`, the same repository paths as the backup unit.

Reason: the default restic cache is under `$HOME`, which `ProtectHome` hides. restic takes a non-exclusive lock in the repository even to read it, and an rclone remote can be a directory on this host.

Applies to: `ansible/roles/backup/templates/vpn-backup.service.j2`, `ansible/roles/backup/templates/vpn-backup-restore-drill.service.j2`.

#### Status publication never changes the backup outcome

`publish_outcome` logs a failed status publication and continues.

Reason: the status marker must not change the success or failure contract of the backup command. A marker that is not available stays visible as missing evidence.

Applies to: `ansible/roles/backup/templates/vpn-backup.sh.j2`.

#### The integrity stage follows every new snapshot

After retention, the integrity stage runs `restic check` and requires the latest `vpn-stack` snapshot to be younger than `backup_snapshot_max_age_hours`. A damaged repository or a missing recent snapshot fails the run.

Reason: this check always follows a new snapshot, so it proves that the snapshot survived retention. Missed runs show in the stage times of the status marker, not here.

Applies to: `ansible/roles/backup/templates/vpn-backup.sh.j2`.

#### rclone exit status 3 means the first sync

The remote stage accepts exit status 0 or 3 from `rclone lsf`. Any other nonzero status refuses the sync.

Reason: rclone exits with 3 when the remote directory does not exist yet, which is the first sync.

Applies to: `ansible/roles/backup/templates/vpn-backup.sh.j2`.

## Consequences

- A change to the full-stack scenarios must keep the `ssh-transaction` skip at scenario level and the single-target adapter. A skip moved into `site.yml`, or an adapter that admits more than one host, makes the production SSH transaction optional or lets the fixture converge another host.
- A change to a full-stack toggle or port must regenerate that scenario's listener fixture in the `render-inventory.sh` form, or preflight fails.
- A change to a pinned Xray or Hysteria release must update the fixture checksums to the real values. The fixture certificate expires on 2036-05-20 and needs new material before that date.
- `sshd_bundle.py` must stay install-once. If a bundle generation can overwrite it, the recovery trust chain is lost.
- The inner rescue around firewall compensation must stay, or the egress transaction can stay open after a failed restore.
- `smoke-test` results are not filtered-path evidence and do not cover AmneziaWG. Acceptance must use the node address check and liveness sentinels.
- A new `security_controls.*` role gets a tier but no `toggle_role_map` entry.
- AWG unit activation and firewall restoration must stay inside the complete consumer. A handler, a second firewall intent on retry, or a firewall restore before full runtime compensation can leave the firewall and the tunnels out of step.
- `awg-quick.target` must exist whenever an instance unit refers to it.
- Exporter errors must stay categorical, and the metrics file must stay group-readable, or peer data reaches the journal or node_exporter loses the AWG metrics.
- The Go toolchain marker must stay after the extraction it records, or an interrupted extraction is trusted.
- The checksum regression test must keep its own checksum helpers; expectations taken from the production code cannot catch its regressions.
- The backup script must not let marker publication or a first-sync rclone status change the backup result.

## Alternatives considered

- Running AmneziaWG, WARP and restic inside the full-stack container: rejected for the reasons in [Full-stack scope, disabled roles, collection source and environment](#full-stack-scope-disabled-roles-collection-source-and-environment).
- A cloud sub-account for each pull request instead of the Docker full-stack scenario: rejected on cost; the container still finds cross-role order faults.
- A Galaxy dependency block in the full-stack scenario: rejected because it resolves its relative path against the working directory of the caller.
- Placeholder checksums in the fixture: rejected because the role stops at its integrity gate.
- A `file: state=absent` loop over every owned path: rejected because it costs one remote call per path on every converge and preview.
- An in-host smoke test as delivery evidence: rejected; the node address check and liveness sentinels give that evidence.

The comments recorded no other alternatives.

# 0010 — Baseline, firewall and edge role decisions

> **Status:** Current · **Type:** decision · **Tier:** CORE

Status: Accepted — 2026-12-04

## Context

This record covers the `baseline` and `firewall` roles, the SSH recovery bundle that `baseline` ships under `ansible/roles/baseline/files/`, and four optional roles: `cascade-ingress`, `cdn-front`, `dns-morph-bridge` and `egress-proxy`. [The tiering decision](0002-role-and-doc-tiering.md) and `ansible/role-tiers.yml` classify `baseline` and `firewall` as CORE, `cdn-front` and `egress-proxy` as TACTICAL, `dns-morph-bridge` as RESEARCH and `cascade-ingress` as EXCEPTION. Most decisions below belong to the two CORE roles, so this record uses the CORE tier. The tier of each optional role does not change.

Before this record, the decisions below existed only as source comments. The repository comment ban removed those comments. The code that they explained remains. Decisions that a role `CLAUDE.md`, [ansible/CLAUDE.md](../../ansible/CLAUDE.md) or a how-to page already records are not repeated here. The install-once rule for `sshd_bundle.py` is in [the fixture and playbook decisions](0009-ansible-fixture-playbook-awg-backup-decisions.md).

## Decision

### SSH recovery bundle installation

#### The bundle bootstrap is durable before any unit is enabled

`Bundle.publish` parses `sshd_bundle.py`, then fsyncs the file and its directory, before it enables any unit that runs it.

Reason: the bootstrap file is the stable trust root of the recovery chain. A unit that is enabled before the file is durable can start at the next boot against a missing or torn bootstrap.

Applies to: `ansible/roles/baseline/files/sshd_bundle.py` (`Bundle.publish`).

#### Activation releases the bundle and transaction locks

While `Runtime.activate` runs, `publish` holds only `publisher.lock`. It releases `bundle.lock` and `transaction.lock`, and it takes them again after activation to verify and finish the installation.

Reason: the recovery services need the shared bundle lease and the transaction lock to run. The durable install journal (`install.json`) blocks new SSH mutations while the two locks are free. `publisher.lock` still excludes a second installation.

Applies to: `ansible/roles/baseline/files/sshd_bundle.py` (`Bundle.publish`).

#### An uncertain journal removal writes the journal again

If the removal of `install.json` or the fsync of its directory fails, `publish` writes the journal again and raises `installation-incomplete`.

Reason: an uncertain deletion must not leave a state that permits a new migration.

Applies to: `ansible/roles/baseline/files/sshd_bundle.py` (`Bundle.publish`).

#### Recovery units activate in a fixed order

`Runtime.activate` runs `daemon-reload`, stops `vpn-sshd-recover.timer`, then stops `vpn-sshd-recover.service`, enables `vpn-sshd-boot-recover.service`, enables and starts the timer, starts the service and runs `check-installation`.

Reason: the durable journal already excludes new mutations, and both transaction schemas have proved an idle or terminal state. The timer stops before its worker, so an overdue timer tick cannot race the boot recovery execution. Starting the timer then starts its required boot oneshot first, and the loaded dependencies keep the execution state of both workers.

Applies to: `ansible/roles/baseline/files/sshd_bundle.py` (`Runtime.activate`).

#### The shared bundle lease survives exec

`Bundle.selected` marks the `bundle.lock` descriptor inheritable before it yields the selected generation.

Reason: the same process then executes the Python of the selected generation. That program must keep the shared bundle lease across `exec`.

Applies to: `ansible/roles/baseline/files/sshd_bundle.py` (`Bundle.selected`).

#### Status reads the candidate schema without a second lock

`Runtime.status` loads `sshd_transaction.py` from the generation that it checks (the previous or the candidate generation) and reads the receipt through that module's `Transaction._load`. It does not take `transaction.lock`.

Reason: every caller already holds `transaction.lock`: `publish`, and `selected` while an installation journal is pending. A second acquisition would lock recursively. The generation's own implementation reads the state with the schema that wrote it.

Applies to: `ansible/roles/baseline/files/sshd_bundle.py` (`Runtime.status`, `Bundle._terminal`).

#### A timeout kills the process group before the leader is reaped

When a command times out or exceeds its output limit, the runner sends SIGKILL to the whole process group and only then waits for the leader. It does not poll or reap the leader first.

Reason: descendants can keep the output pipe open after their leader exits. If the leader is reaped first, its process group identity can be reused, and the descendants stay alive.

Applies to: `ansible/roles/baseline/files/sshd_bundle.py` (`Runtime.command`), `ansible/roles/baseline/files/sshd_migrate.py` (`_command`).

### SSH migration helper

#### Sibling modules load only from root-owned adjacent paths

When `sshd_migrate.py` runs as a program, `_module` loads `sshd_transaction` and `sshd_ownership` by file path. First it requires that the directory and every ancestor is a root-owned directory without group or world write permission, and that each module is a root-owned, single-link regular file without group or world write permission.

Reason: the helper runs under `python3 -I`, which does not add the script directory to `sys.path`. Modules must never come from `PYTHONPATH` or from the working directory of the operator.

Applies to: `ansible/roles/baseline/files/sshd_migrate.py` (`_module`).

#### The activation clock is CLOCK_MONOTONIC

`activation_clock` reads `CLOCK_MONOTONIC` in microseconds.

Reason: the fence compares it with the systemd `ExecMain*TimestampMonotonic` values. systemd records those values on `CLOCK_MONOTONIC`, not on the `CLOCK_BOOTTIME` clock that the transaction leases use.

Applies to: `ansible/roles/baseline/files/sshd_migrate.py` (`activation_clock`).

#### The activation fence ignores the timer SubState

The fence compares unit snapshots without the `SubState` of `vpn-sshd-recover.timer`.

Reason: the timer changes between `waiting` and `running` while its pinned worker runs. Both states are active, and other checks validate them.

Applies to: `ansible/roles/baseline/files/sshd_migrate.py` (`activation_fence`, `stable`).

#### Contention evidence must follow lock acquisition

The fence accepts an exit-75 worker result only when that execution started strictly after the caller acquired the transaction lock.

Reason: only such an execution can be contention that the caller's own lock caused. An earlier execution is unrelated evidence.

Applies to: `ansible/roles/baseline/files/sshd_migrate.py` (`activation_fence`).

#### Recovery output contains only the status

For `recover` and `boot-recover`, the helper prints only the `status` field.

Reason: this output goes to the systemd journal. The full receipt contains the active transaction nonce, which authorizes `apply` and `confirm`.

Applies to: `ansible/roles/baseline/files/sshd_migrate.py` (`main`).

#### Periodic and boot recovery treat busy differently

A periodic `recover` that finds the transaction busy prints `deferred` and exits 75. A `boot-recover` that finds it busy fails.

Reason: periodic recovery tries again on the next timer tick. Boot recovery must fail, so that SSH listeners do not start over an uncertain SSH state.

Applies to: `ansible/roles/baseline/files/sshd_migrate.py` (`main`).

### SSH ownership and transaction state

#### Scratch space falls back only to the resolved /tmp

When `SCRATCH_ROOT` (`/run/vpn-sshd-validation`) does not exist, scratch space falls back only to the resolved `/tmp`. Every ancestor must be a root-owned directory without group or world write permission; only `/tmp` itself may be writable, and then only with the sticky bit.

Reason: the ambient `TMPDIR` and the process-wide cached directory of `tempfile` are not trust roots for root-run SSH policy validation.

Applies to: `ansible/roles/baseline/files/sshd_ownership.py` (`_scratch_parent`).

#### Effective sshd keywords are compared in lower case

The keywords of `sshd -T` output are converted to lower case before comparison.

Reason: OpenSSH 10 prints keywords in their documented case. Earlier releases print them in lower case.

Applies to: `ansible/roles/baseline/files/sshd_ownership.py` (`_effective_outputs`).

#### Ownership migration changes file content only

The plan validator rejects an `sshd-ownership` plan if the `exists`, `mode`, `uid` or `gid` of any file changes. A missing `sshd_config.d/50-cloud-init.conf` must stay missing; every other owned file must already exist.

Reason: an ownership-only migration rewrites content. It must not create, delete or change the permissions of files.

Applies to: `ansible/roles/baseline/files/sshd_transaction.py` (`_plan`).

#### The initialized marker prevents a false idle state

`prepare` writes the `initialized` marker atomically before it saves the prepared state. When `transaction.json` is missing but the marker exists, `_load` refuses with `state-missing`.

Reason: the marker survives the loss of the prepared state, so a lost state file is never read as an idle node. A crash between the two writes leaves an explicit orphan, never permission to ignore an unknown transaction at the next boot.

Applies to: `ansible/roles/baseline/files/sshd_transaction.py` (`Transaction.prepare`, `Transaction._load`).

#### Commit leaves recovery installed

`confirm` saves a durable `committed` record and leaves the recovery units installed and enabled.

Reason: the durable terminal record makes later timer callbacks no-ops. Recovery must never be cancelled before that record is fsynced.

Applies to: `ansible/roles/baseline/files/sshd_transaction.py` (`Transaction.confirm`).

### Baseline host policy

#### Stock cloud-image accounts are removed

Baseline removes the accounts in `baseline_stock_accounts` (`ubuntu`, `debian`, `linuxuser`) and their lines in `/etc/sudoers.d/90-cloud-init-users`. It keeps the managed admin user (`ansible_user`) and every account in `baseline_ssh_extra_allowed_users`.

Reason: cloud-init created these accounts before the cloud-init template dropped its `default` user entry. They keep passwordless sudo beside the managed admin user, which is an unmanaged privileged path.

Applies to: `ansible/roles/baseline/defaults/main.yml`, `ansible/roles/baseline/tasks/main.yml`.

#### Connection tracking memory bound and UDP timeouts

[The baseline notes](../../ansible/roles/baseline/CLAUDE.md) record the `baseline_conntrack_max` budget. Its value bounds memory: one entry costs about 320 bytes, so 131072 entries stay near 42 MiB on the smallest node. `baseline_conntrack_udp_timeout` (60 s) applies to a UDP flow without a reply. `baseline_conntrack_udp_timeout_stream` (180 s) applies to a flow with traffic in both directions.

Reason: 180 s covers a QUIC idle period behind AmneziaWG NAT. The shorter unreplied timeout releases one-way flows early.

Applies to: `ansible/roles/baseline/defaults/main.yml`.

#### Admin key admission compares credentials, one key at a time

The uniqueness check on `admin_ssh_public_keys` compares only the key type and the base64 body of each key. The OpenSSH check passes each key to `ssh-keygen -l` separately on stdin.

Reason: the same key with a different comment is the same credential and counts as a duplicate. `ssh-keygen` accepts a file when it finds any valid key in it, so a check of the joined list would let an invalid key through.

Applies to: `ansible/roles/baseline/tasks/main.yml`.

#### Resolver tasks need a real systemd-resolved unit

`resolver.yml` runs only when `service_facts` lists `systemd-resolved.service` with a status other than `not-found`.

Reason: `service_facts` also lists units that other units only refer to, with the status `not-found`. Images without the systemd-resolved package have such an entry.

Applies to: `ansible/roles/baseline/tasks/main.yml`.

#### The baseline Molecule fixture keeps first-connect and idempotence valid

The converge play does not set `ansible_user`; it connects as root, which `molecule.yml` sets in `host_vars`. `prepare.yml` creates the stock `ubuntu` account and its cloud-init sudo line.

Reason: an `ansible_user` pinned to the admin user forces the first connection to use a user that does not exist yet, so the pre-tasks that create that user cannot run. Prepare runs once before converge, so the idempotence run does not create the account again for the role to remove and report as a change.

Applies to: `ansible/roles/baseline/molecule/default/converge.yml`, `ansible/roles/baseline/molecule/default/prepare.yml`.

### Check mode

#### Service actions skip units that the dry run has not installed

In check mode, a systemd start, restart or enable is skipped when the task that would create the unit reports a change: a changed service-address unit file in `baseline`, and a changed squid package install in `egress-proxy`.

Reason: check mode writes no unit file and installs no package, so systemd does not know the unit yet and the action would fail the dry run. A real run always performs the action.

Applies to: `ansible/roles/baseline/tasks/service-addresses.yml`, `ansible/roles/egress-proxy/handlers/main.yml` (`Restart egress proxy`), `ansible/roles/egress-proxy/tasks/main.yml` (`Enable and start squid`).

#### The UFW status probe runs in check mode

The `ufw status` probe sets `check_mode: false`.

Reason: the disable task reads the registered stdout. A probe skipped in check mode leaves that value undefined and stops dry runs on provider images that preinstall UFW.

Applies to: `ansible/roles/firewall/tasks/retire-provider-ufw.yml`.

### Firewall

#### The firewall loads the split-hop-ingress defaults itself

When split-hop ingress is enabled and the play did not import that role, the firewall role loads `split-hop-ingress/defaults/main.yml` with `include_vars`.

Reason: `site.yml` imports `split-hop-ingress` with `public: true`, which exposes its interface defaults. The credential rotation path includes the firewall without that import, so the firewall template would lack those variables.

Applies to: `ansible/roles/firewall/tasks/main.yml`.

#### Split-hop family guard users equal the transport-egress users

`split_hop_ingress_family_users` lists `transport-normalizer` and `transport-gateway`. These names must stay equal to the recipient users of the `transport-egress` role (`transport_egress_normalizer_user`, `transport_egress_gateway_user`). In split-hop family scope on Node A, AmneziaWG forwards through the tunnel and the shared UID guard covers these users.

Reason: the guard resolves the names with `getent` and adds their UIDs to the split-hop egress boundary. A mismatch leaves a recipient user outside the guard. `tests/unit/test_split_hop_family_egress.py` checks the equality.

Applies to: `ansible/roles/firewall/defaults/main.yml`, `ansible/roles/split-hop-ingress/defaults/main.yml`.

#### The boot recovery requirement link is reconciled on every run

The link `nftables.service.requires/vpn-tailnet-network-boot-recover.service` is ensured on every run, not only when the unit copy changed.

Reason: an interrupted upgrade can write the new unit bytes before it creates the link. A task keyed on the copy result would never repair the link.

Applies to: `ansible/roles/firewall/tasks/main.yml`.

#### The Tailnet SSH fragment declares only two typed sets

The transaction-owned include `/etc/nftables.d/vpn-tailnet-ssh-sets.nft` may declare only the `vpn_tailnet_ssh_v4` and `vpn_tailnet_ssh_v6` sets, in the `schema=1` grammar. The role validates the fragment before it installs the complete candidate ruleset.

Reason: a process outside the template writes the fragment. The fixed grammar prevents it from adding rules to `inet filter`.

Applies to: `ansible/roles/firewall/templates/nftables.conf.j2`, `ansible/roles/firewall/tasks/main.yml`.

#### Policy offender sets use per-element timeouts

`policy_offenders` and `policy_offenders6` declare `flags timeout` without a default timeout.

Reason: `policy-ratelimit.service` fills the sets and gives each element its own timeout when it adds it.

Applies to: `ansible/roles/firewall/templates/nftables.conf.j2`.

#### The CDN front filters IPv6 origins explicitly

A separate set, `cdn_front_origins_v6`, restricts the CDN front port for IPv6 sources.

Reason: the CDN front nginx vhost also listens on `[::]` on `cdn_front.port`. IPv4-only filtering leaves the IPv6 listener open.

Applies to: `ansible/roles/firewall/templates/nftables.conf.j2`.

#### Ruleset comparison ignores set element expiry

Before it compares nft JSON, the consumer removes the `expires` field from set elements.

Reason: the remaining lifetime changes between two reads. The native patch never creates the set again or resets the timeout of an element, so expiry is not a policy difference.

Applies to: `ansible/roles/firewall/files/firewall_consumer.py` (`stable`).

#### Strict output admits fixed host infrastructure ports

With `firewall_egress_policy: strict`, output accepts UDP and TCP 53, TCP 853, UDP 123 and TCP 80 and 443. With WARP outbound enabled, it also accepts UDP 2408, 500 and 4500.

Reason: the fixed ports carry host infrastructure: the resolver (plain DNS and DNS over TLS), time sync, package updates, geodata refresh, backup remotes, monitoring alerts and HTTPS APIs. The WARP ports are its control and data plane; the owned namespace carries its underlay.

Applies to: `ansible/roles/firewall/templates/nftables.conf.j2`.

#### The Hysteria hopping redirect follows the listener family

When the hopping range of the contract entry is single-family, the REDIRECT rule adds `meta nfproto` for that family.

Reason: a single-family hopping range must not redirect traffic of the closed family to the listener port.

Applies to: `ansible/roles/firewall/templates/nftables.conf.j2` (`hopping_family`).

### Optional edge roles

#### Only the exact missing-FIB-table reply counts as clean routing state

The cascade routing-table inspection accepts exit code 2 only when stdout is empty and stderr is exactly `Error: ipv4: FIB table does not exist.` followed by `Dump terminated`. Every other non-zero exit fails the play.

Reason: iproute2 returns exit code 2 when the requested IPv4 table was never created, which is clean state. Any other failure means unknown state, and the inert scaffold must not write over unknown state.

Applies to: `ansible/roles/cascade-ingress/tasks/historical-state.yml`.

#### The legacy cron.daily refresh entry is removed

The `cdn-front` role deletes `/etc/cron.daily/cdn-front-refresh-cf-prefixes` on every converge.

Reason: scheduling moved to `cdn-front-prefix-refresh.timer`. An old cron entry on an upgraded host would run the refresh twice.

Applies to: `ansible/roles/cdn-front/tasks/enable.yml`.

#### The prefix refresh proves the real-IP candidate in the deployed configuration

The refresh installs the candidate real-IP include for a moment, runs `nginx -t` against the complete deployed configuration, and restores the previous include. It does this before it changes live nftables state.

Reason: standalone validation of the candidate does not prove that the include works in the deployed server context. The restore before the firewall step keeps the live state consistent if a later step fails.

Applies to: `ansible/roles/cdn-front/templates/refresh-cf-prefixes.sh.j2`.

#### The prefix refresh checks the rollback batch before it applies

When `cdn_front.origin_firewall` is true, the refresh writes the forward batch and a rollback batch from the old caches, checks both with `nft -c`, then applies the forward batch as one transaction.

Reason: a rollback batch that fails validation leaves the origin firewall without recovery after a later failure. One batch replaces the IPv4 and IPv6 sets together.

Applies to: `ansible/roles/cdn-front/templates/refresh-cf-prefixes.sh.j2`.

#### DNS-Morph secret fields have empty defaults

`dns_morph_bridge_secrets` declares `signing_key`, `binary_url` and `binary_sha256` with empty values. The real values come from SOPS at deploy time.

Reason: `scripts/check-secrets-coverage.py` resolves template variables against role defaults. The empty defaults let it accept the template references when the role is disabled and the operator has not filled the example secrets block.

Applies to: `ansible/roles/dns-morph-bridge/defaults/main.yml`.

#### DNS-Morph retirement reads shared units with one strict query

Retirement reads `LoadState` and `SubState` of `unbound.service` and `systemd-resolved.service` with one `systemctl show --value` call, not with `service_facts`. It fails unless exactly four values come back and both load states are `loaded`, `masked` or `not-found`.

Reason: systemctl prints `LoadState` and then `SubState` for each unit in argument order. The positional parse is valid only for that exact shape, so any other output is refused, not misread.

Applies to: `ansible/roles/dns-morph-bridge/tasks/disable.yml`.

#### The allowed CONNECT probe uses a host that converge does not map

The allowlisted CONNECT probe in the `egress-proxy` verify play targets a second allowlisted provider API host, not the name that converge maps in `/etc/hosts`.

Reason: converge maps that name to an unroutable documentation address, so that the `hosts_file_mapped_ipv4` probe proves that the `dstdomain -n` ACL does not admit an IP literal through a reverse lookup. squid's one-minute connect timeout to that address outlasts the 30-second socket read of the probe.

Applies to: `ansible/roles/egress-proxy/molecule/default/verify.yml`, `ansible/roles/egress-proxy/molecule/default/converge.yml`.

## Consequences

- The SSH recovery bundle must keep its durability order: bootstrap fsync before unit enablement, the `initialized` marker before the prepared state, and a durable `committed` record before any recovery is cancelled. A change in this order can leave a node that boots against a torn bootstrap or reads a lost transaction as idle.
- The lock protocol of `publish` and `selected` must stay as it is. If activation keeps `bundle.lock` or `transaction.lock`, the recovery services cannot run. If the lease is not inheritable, the selected generation runs without it.
- Activation fence evidence must keep the monotonic clock, the timer `SubState` exception and the strict lock-acquisition bound. Without them, the fence rejects valid recovery runs or accepts unrelated ones.
- Recovery journal output must never include the transaction nonce. Boot recovery must keep failing on busy.
- Bundle module loading and scratch space must keep their root-ownership checks. Without them, root SSH validation can run code or write files from an untrusted path.
- A check-mode skip must stay keyed to the planned creation of the unit. A wider skip hides real failures; no skip breaks first dry runs.
- `split_hop_ingress_family_users` must change together with the `transport-egress` users in both role defaults, or a recipient user escapes the split-hop boundary.
- New strict-output ports or WARP ports need a reason of the same kind as above. Strict egress is not a privacy boundary for proxy traffic (see [the firewall notes](../../ansible/roles/firewall/CLAUDE.md)).
- The CDN prefix refresh must validate the include in the deployed context and check its rollback batch before any live nftables change.
- The DNS-Morph retirement parse and the cascade FIB-table check must keep their exact output shapes. A looser match can treat unknown state as clean.

## Alternatives considered

- Validating the joined admin key list with one `ssh-keygen` call: rejected, because `ssh-keygen` accepts a file that contains any valid key.
- Reaping or polling the command leader before the process group kill: rejected, because descendants can outlive the leader and its group identity can be reused.
- The `CLOCK_BOOTTIME` clock for the activation fence: rejected, because systemd timestamps use `CLOCK_MONOTONIC`.
- The ambient `TMPDIR` or the cached `tempfile` directory for scratch space: rejected, because neither is a trust root.
- Taking `transaction.lock` again in `Runtime.status`: rejected, because its caller already holds it.
- Pinning `ansible_user` to the admin user in the baseline converge play, and creating the stock account in converge: rejected for the reasons in [The baseline Molecule fixture keeps first-connect and idempotence valid](#the-baseline-molecule-fixture-keeps-first-connect-and-idempotence-valid).
- Keying the boot recovery link on the unit copy result: rejected, because an interrupted upgrade would never be repaired.
- IPv4-only CDN origin filtering: rejected, because the vhost also listens on IPv6.
- Standalone validation of the real-IP candidate alone: rejected, because it does not prove the deployed server context.
- `service_facts` for DNS-Morph retirement: replaced by one `systemctl show` call with a strict shape check.
- A cron.daily entry for the prefix refresh: replaced by the systemd timer.
- Probing the hosts-mapped allowlisted name for the allowed CONNECT case: rejected, because the connect timeout outlasts the probe.

The comments recorded no other alternatives.

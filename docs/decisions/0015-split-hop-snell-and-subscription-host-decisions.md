# 0015 — Split-hop, Snell and subscription-host role decisions

> **Status:** Current · **Type:** decision · **Tier:** TACTICAL

Status: Accepted — 2026-12-04

## Context

This record covers four Ansible roles: `snell`, `split-hop-egress`, `split-hop-ingress` and `subscription-host`. [The tiering decision](0002-role-and-doc-tiering.md) and [`ansible/role-tiers.yml`](../../ansible/role-tiers.yml) classify `subscription-host` as TACTICAL and the other three roles as RESEARCH. Most decisions below belong to `subscription-host`, so this record uses the TACTICAL tier. The tier of each role does not change.

Before this record, the decisions below existed only as source comments. The repository comment ban removed those comments. The code that they explained remains. Decisions that [the split-hop topology decision](0003-split-hop-relay-topology.md), [the subscription plane reference](../reference/subscription-plane.md), [the subscription host separation how-to](../how-to/subscription-host-separation.md) or [the bundle reference](../reference/ripdpi-bundle.md) already records are not repeated here. Examples are the outbound-only payload mirror, the empty expiry that clears a deadline, and the validation of a whole field report before any counter changes.

## Decision

### Snell

#### The production-refusal check includes `enable.yml` directly

The Molecule check for the prerelease production refusal includes the `snell` role with `tasks_from: enable`, not through `main.yml`.

Reason: `main.yml` wraps the lifecycle in a `rescue` that replaces the failure with the categorical message `snell-runtime-activation-failed`. The check asserts that the refusal message contains `staging-only`. Only a direct include of `enable.yml` keeps that cause visible.

Applies to: `ansible/roles/snell/molecule/default/verify.yml` (task `Verify prerelease production refusal`), `ansible/roles/snell/tasks/main.yml`.

### Split-hop tunnel

#### The tunnel interface is `shop0`

The split-hop WireGuard interface is `shop0` in both roles. It is never `awg0`.

Reason: a host can run a split-hop role and the `amneziawg` role together. A shared interface name would make the two roles collide.

Applies to: `ansible/roles/split-hop-egress/defaults/main.yml` (`split_hop_egress.wg_interface`), `ansible/roles/split-hop-ingress/defaults/main.yml` (`split_hop_ingress.wg_interface`).

#### The tunnel subnet is a pinned /30

The tunnel subnet is `10.200.0.0/30`. Node A is `.1` and Node B is `.2`.

Reason: a /30 is sufficient for a two-peer link. A pinned subnet keeps the roles idempotent; an allocated subnet could change between runs.

Applies to: `ansible/roles/split-hop-egress/defaults/main.yml` (`tunnel_subnet`, `node_a_address`, `node_b_address`), `ansible/roles/split-hop-ingress/defaults/main.yml` (`node_a_address`, `node_b_address`).

#### Retirement keeps a tunnel that the paired role owns

A disabled split-hop role removes `wg-quick@shop0` and `/etc/wireguard/shop0.conf` only when the paired role is not enabled on the host, or when the host is subscription-only. It always removes its own policy loader and policy file.

Reason: the ingress role (Node A) and the egress role (Node B) own the same tunnel unit and configuration name. An unconditional removal by the disabled role tears down the live tunnel of the enabled role.

Applies to: `ansible/roles/split-hop-egress/tasks/disable.yml`, `ansible/roles/split-hop-ingress/tasks/disable.yml` (`_split_hop_tunnel_retired`).

#### Check mode skips unit enablement while the package or unit is only planned

In check mode, both roles skip the task that enables `wg-quick@` when the package install reports a change. The egress role also skips the enablement of its boot policy loader when the package install or the loader unit template reports a change.

Reason: `wireguard-tools` ships the `wg-quick@` template unit. A fresh check-mode run only plans the package and the loader unit file, so systemd cannot see the unit and the enable task fails.

Applies to: `ansible/roles/split-hop-egress/tasks/enable.yml`, `ansible/roles/split-hop-ingress/tasks/enable.yml`.

#### The family identity lookup accepts `getent` exit status 2

The `getent passwd` lookup of the family recipient users accepts exit status 0 and 2. The next assert refuses when any family UID is missing.

Reason: `getent` exits with status 2 when any requested user is absent. A failed lookup task would hide the reason. The assert then fails with the categorical `split-hop-family-authority-missing` message.

Applies to: `ansible/roles/split-hop-ingress/tasks/boundary.yml`.

#### The ingress boundary loader starts before recipient egress units

The ingress boundary loader has `Before=` on `wg-quick@shop0` and the `ripdpi-transport-generation`, `ripdpi-transport-normalizer` and `ripdpi-transport-direct` services.

Reason: at boot, a recipient egress unit that starts before the boundary can send traffic through the uplink. The boot order gives the same guarantee that the `site.yml` task order gives on a first deployment.

Applies to: `ansible/roles/split-hop-ingress/templates/split-hop-ingress-policy.service.j2`.

#### systemd-networkd does not manage foreign rules and routes on Node A

The role installs `/etc/systemd/networkd.conf.d/50-split-hop-ingress.conf` with `ManageForeignRoutingPolicyRules=no` and `ManageForeignRoutes=no`. It does not restart systemd-networkd, because each new start reads the file first.

Reason: the role adds the fwmark rule and the unreachable fallback one time, when the boundary loader starts. On an Ubuntu 24.04 pilot node, automatic updates restarted systemd-networkd on 2026-12-03 and 2026-12-10. By default systemd-networkd deletes rules and routes that it did not create, so the marked traffic no longer reached the tunnel and the egress guard dropped it for 20 days. The rules setting alone keeps the rule but not the fallback route.

Applies to: `ansible/roles/split-hop-ingress/tasks/boundary.yml`.

### Subscription delivery

#### The delivery backend listens on loopback only

`subscription.bootstrap_listen_addr` must be `127.0.0.1` or `::1`. The role refuses other values.

Reason: nginx is the only intended peer. nginx applies the rate limit and supplies the client address that the backend records in its read audit. A direct peer bypasses both.

Applies to: `ansible/roles/subscription-host/tasks/enable.yml`.

#### Delivery uses its own port

The subscription virtual host listens on its own port, not on the transport port.

Reason: the transport endpoint and the delivery endpoint stay separate in the network topology.

Applies to: `ansible/roles/subscription-host/templates/subscription.conf.j2`.

#### The CSP allows only inline style and same-origin images

The Content-Security-Policy is `default-src 'none'` with `style-src 'unsafe-inline'` and `img-src 'self'`. It follows the public site header baseline.

Reason: static recipient pages use only an inline `<style>` block and the same-origin QR image. They have no script, frame or form target, so no other source is necessary.

Applies to: `ansible/roles/subscription-host/templates/subscription.conf.j2`.

#### The TLS preflight checks the hostname with `openssl verify`

The preflight trusts only the supplied leaf (`-trusted` with `-partial_chain`, and no CA file, path or store). It runs `openssl verify` with `-purpose sslserver` and `-verify_hostname` to check identity, dates and extended key usage. Certificate issuance stays with the operator.

Reason: `openssl x509 -checkhost` exits with status zero on a hostname mismatch, so it cannot fail the preflight. `openssl verify` exits nonzero on a mismatch.

Applies to: `ansible/roles/subscription-host/files/subscription_tls.py`.

### Bootstrap consumption

#### The tombstone is durable before delivery, and a lost race delivers nothing

The service creates an external no-follow consumption marker with `O_EXCL`, syncs it, and only then sends the bootstrap payload. When the create fails because the marker exists, the process does not send the payload that it already read.

Reason: a mirror generation can restore the payload file on a later pull, so deleting the payload cannot prove consumption. When the marker exists, another service process won the durable consume race. A second delivery would make a single-use token deliver twice.

Applies to: `ansible/roles/subscription-host/templates/vpn-bootstrap.py.j2` (`_record_bootstrap_consumption`, the single-use path of the request handler).

#### The consumption directory identity is pinned, and the marker is read back by name

The service records the `(st_dev, st_ino)` of the consumption directory on first open. Every later open must match it for the life of the process. After the marker write and sync, the service confirms consumption through `_bootstrap_consumed` by path.

Reason: a replaced directory can hide a consumed token and allow a bootstrap replay. The readback by name catches a directory swap after the marker write. The pinned identity blocks a later resurrection.

Applies to: `ansible/roles/subscription-host/templates/vpn-bootstrap.py.j2` (`_open_consumption_directory`, `_record_bootstrap_consumption`).

#### State directory and lock identity are checked again after locking

After the service takes the `flock`, it calls `stat` on the subscription directory and the lock file by name. Both must match the inodes that it opened.

Reason: a directory or lock swap between open and lock would split publishers across different authorities.

Applies to: `ansible/roles/subscription-host/templates/vpn-bootstrap.py.j2` (state authority lock).

#### Directory fsync `EINVAL` is tolerated only off Linux

An `EINVAL` from a directory `fsync` is ignored only when `sys.platform` is not `linux`. On Linux, every error fails the operation.

Reason: the test fixture filesystem on macOS rejects a directory `fsync`. Production Linux must confirm the durability boundary before delivery or publication.

Applies to: `ansible/roles/subscription-host/templates/vpn-bootstrap.py.j2`, `ansible/roles/subscription-host/templates/vpn-sub-mirror.py.j2`.

#### An expired bootstrap payload is purged; an expired subscription is kept

On expiry, the service removes the single-use bootstrap payload and its metadata. It keeps an expired `/sub/` payload.

Reason: after the purge, the next bootstrap read returns 410 at once. A kept `/sub/` payload keeps delivery authority, so the issuer can refresh it atomically.

Applies to: `ansible/roles/subscription-host/templates/vpn-bootstrap.py.j2` (expired path of the request handler).

#### The migration snapshot reads authority conservatively

The migration snapshot reads and validates every revocation entry. It does not stop at the first match. It counts a bootstrap grant with a missing or invalid expiry as active, and it never copies a consumed grant.

Reason: an early matching entry must not hide a later malformed entry. A hash cannot recover the issuance time of a token, so the conservative count prevents a controller handover from a silent reset of consumption authority.

Applies to: `ansible/roles/subscription-host/templates/vpn-bootstrap.py.j2` (`_migration_revocations`, `_migration_bootstrap_count`).

### Payload mirror

#### Mirror credentials stay outside the payload directory

The rsync pull key, the pinned host key and the restic password file default to `/etc/vpn-subscription`, outside `subscription_dir`. The Molecule scenario sets a stub pull key so that the key task runs and `verify.yml` proves that the key survives a pull with `--delete`.

Reason: `rsync --delete` reconciles the destination with a source tree that holds only `sub/` and `bootstrap/`. A credential under `subscription_dir` is deleted on the first pull. `/etc/vpn-subscription` belongs to `vpn-sub-mirror`, is never an rsync or restic target, and the delivery service user cannot read it.

Applies to: `ansible/roles/subscription-host/defaults/main.yml` (`subscription.mirror.ssh_key_path`, `ssh_known_hosts_path`, `restic_password_file`), `ansible/roles/subscription-host/tasks/mirror.yml`, `ansible/roles/subscription-host/molecule/default/vars/main.yml` (`subscription.mirror.ssh_key`).

#### Mirror input patterns end with `\Z`

The regular expressions that validate mirror inputs end with `\Z`, not `$`.

Reason: Python `$` also matches before a trailing line break. A value that ends in a newline would pass validation and then split the command line of the rendered fetch script. `\Z` matches only at the true end of the string.

Applies to: `ansible/roles/subscription-host/tasks/mirror.yml`.

#### Check mode skips tasks owned by a mirror user that does not exist yet

In check mode, the role looks up `vpn-sub-mirror` with `getent`. It skips each task that sets that user as owner when the user does not exist.

Reason: check mode does not create the user. A file task that names a missing owner fails on a path that already exists, so a dry run on a fresh host would fail.

Applies to: `ansible/roles/subscription-host/tasks/mirror.yml`.

#### The fetched tree is readable only through the delivery group

`/var/lib/vpn-sub-mirror` belongs to `vpn-sub-mirror` with group `vpn-bootstrap` and mode `0750`. After each pull, the fetch script makes the staged tree readable inside itself (`u=rwX,go=rX`).

Reason: the delivery service reads the fetched tree through its group membership. All other users cannot enter the directory. Access control comes from the `0750` parent, so source or snapshot modes must not block the delivery user.

Applies to: `ansible/roles/subscription-host/tasks/mirror.yml`, `ansible/roles/subscription-host/templates/vpn-sub-mirror-fetch.sh.j2`.

#### The rsync remote shell is built from pinned, space-free parts

The host-key and forwarding options come before `subscription.mirror.ssh_opts`. The script joins the ssh command array into one `-e` string for rsync.

Reason: ssh keeps the first value of each option, so a pinned option that comes first cannot be overridden. rsync splits the `-e` string on spaces. The role admits key and known-hosts paths without spaces, and `ssh_opts` admits only a port option (`-p 2222` or `-o Port=2222`) whose words split correctly, so that split is exact.

Applies to: `ansible/roles/subscription-host/templates/vpn-sub-mirror-fetch.sh.j2`, `ansible/roles/subscription-host/tasks/mirror.yml`.

#### The fetch unit has a 15-minute start timeout

The oneshot fetch unit has `TimeoutStartSec=15min`.

Reason: a stalled build worker would otherwise keep the start job open with no limit. The timer does not fire again while the unit is still starting.

Applies to: `ansible/roles/subscription-host/templates/vpn-sub-mirror-fetch.service.j2`.

#### The restic cache uses the unit cache directory

`CacheDirectory=vpn-sub-mirror` and `RESTIC_CACHE_DIR=/var/cache/vpn-sub-mirror` hold the restic index cache.

Reason: the mirror user has the home `/nonexistent`, so the default restic cache location is not available.

Applies to: `ansible/roles/subscription-host/templates/vpn-sub-mirror-fetch.service.j2`.

#### The fetch unit differs from the delivery hardening in two places

The fetch unit copies the `vpn-bootstrap.service` hardening with two changes. It omits `MemoryDenyWriteExecute`. After it denies `@privileged` and `@resources`, it allows `setrlimit` again.

Reason: rsync, ssh and restic can map writable and executable pages on some libc builds, and `MemoryDenyWriteExecute` would kill them. rsync calls `setrlimit` at startup, and the default seccomp action is `SIGSYS`, so a denied `setrlimit` kills every pull.

Applies to: `ansible/roles/subscription-host/templates/vpn-sub-mirror-fetch.service.j2`.

#### Stage cleanup is fd-relative and does not apply the generation contract

The publisher removes a stage with `shutil.rmtree` and `dir_fd` on an opened and verified generation root descriptor. It refuses when `rmtree.avoids_symlink_attacks` is false. A leftover `.stage-` entry from an interrupted publisher run goes to this stage-only cleaner. The cleaner does not validate it against the immutable generation payload contract.

Reason: the fd-relative implementation removes child symlinks as links and refuses a replaced root. It does not resolve the root through a pathname, so a swapped symlink cannot redirect the deletion. A run can stop before `_validate_and_harden` gives the copied payload nodes their private modes. The stage root is still the private `0700` directory of the publisher, so the generation contract must not judge untrusted pull data.

Applies to: `ansible/roles/subscription-host/templates/vpn-sub-mirror.py.j2` (`_remove_stage_tree`, `_prepare_generation_root`).

#### Fetched payload files open with `O_NOFOLLOW` and `O_NONBLOCK`

The publisher opens each fetched payload file with `O_NOFOLLOW | O_NONBLOCK`. Then `fstat` must show a regular file.

Reason: `O_NOFOLLOW` refuses a symlink that replaces the file after the `is_symlink` check. `O_NONBLOCK` stops a planted FIFO from blocking the publisher before the regular-file check.

Applies to: `ansible/roles/subscription-host/templates/vpn-sub-mirror.py.j2`.

#### Retirement reads unit states in one ordered query

Retirement queries all owned units in one `systemctl show --property=LoadState --value` call.

Reason: systemctl prints one load state for each named unit, in argument order. The role maps the output lines to `cmd[4:]`, the unit names of the same command, and fails when the counts differ. A new option before the unit names must move that index.

Applies to: `ansible/roles/subscription-host/tasks/disable.yml`.

### Field-report ingest

#### Top-N candidate tracking is capped

The ingest tracks at most 4096 candidate keys in each window for the top-N choice (`CANDIDATE_CAP`).

Reason: the cap bounds memory when clients flood the ingest with distinct network or country values.

Applies to: `ansible/roles/subscription-host/files/vpn-field-report.py`.

#### Each connection has a total deadline that shuts the socket down

Each connection has a total deadline of 5 seconds (`REQUEST_DEADLINE_SECONDS`). A timer calls `shutdown(SHUT_RDWR)` on the connection when the deadline expires. The timer ignores an `OSError` from that call.

Reason: the server handles one connection at a time. A client that sends one byte inside each per-read timeout would otherwise hold the process. nginx buffers the whole body before it connects, so a real request finishes far inside the deadline. The shutdown makes the blocked read return at once, so the request fails closed. An `OSError` means that the peer or `finish()` already closed the socket, so nothing is left to unblock.

Applies to: `ansible/roles/subscription-host/files/vpn-field-report.py` (`setup`, `expire`).

#### Stall-shape series have their own small budget

Stall-shape label sets use a cap of `max_series // STALL_SHARE`, with `STALL_SHARE = 8`. Overflow folds into one set for each protocol.

Reason: stall shapes are diagnostic detail. The rest of the series budget stays available for attempts and failures, which matter more.

Applies to: `ansible/roles/subscription-host/files/vpn-field-report.py`.

#### ASN dataset read bounds come from the pinned build

A dataset read refuses a line longer than 4096 bytes (`MAX_LINE_BYTES`) and a decompressed stream larger than 256 MiB (`MAX_DATASET_BYTES`).

Reason: the pinned ip2asn build has 719149 lines, with a longest line of 256 bytes and 55 MB in total. The bounds refuse a crafted stream before one line or the whole read can grow past the 128M unit memory limit.

Applies to: `ansible/roles/subscription-host/files/vpn-field-report.py`.

#### The latency histogram has no `_sum` series

`vpn_field_report_latency_seconds` is exported with `_bucket` and `_count` series only.

Reason: client reports carry only bucket counts, so no sum can be computed.

Applies to: `ansible/roles/subscription-host/files/vpn-field-report.py`.

#### The cohort token check compares both slots every time

`token_ok` compares the presented token with `hmac.compare_digest` against the current slot and the previous slot on every request. It combines the results after both comparisons.

Reason: a short-circuit would let response timing show which slot matched.

Applies to: `ansible/roles/subscription-host/files/vpn-field-report.py` (`token_ok`).

#### The server accepts only on the inherited Unix socket

`QuietServer` calls `socketserver.BaseServer.__init__` and assigns the inherited listener. It does not call `TCPServer.__init__`.

Reason: the systemd socket unit owns the address and its permissions. `TCPServer.__init__` would create an `AF_INET` socket, which `RestrictAddressFamilies=AF_UNIX` refuses.

Applies to: `ansible/roles/subscription-host/files/vpn-field-report.py` (`QuietServer`), `ansible/roles/subscription-host/templates/vpn-field-report.service.j2`.

#### Token load errors never print token values

An error from loading the cohort token file names only the failed field. A fixed message replaces an `OSError`.

Reason: cohort tokens are secrets and must not reach the journal.

Applies to: `ansible/roles/subscription-host/files/vpn-field-report.py` (`load_tokens`, `main`).

#### Placeholder cohort tokens are refused

The role refuses a current or previous cohort token that starts with `REPLACE_WITH_`, in any letter case.

Reason: the example value fits the token grammar but is public. Operators issue a real token with `scripts/rotate-cohort-token.sh`.

Applies to: `ansible/roles/subscription-host/tasks/field-report.yml`.

#### The socket restart handler runs before the service restart handler

The `Restart vpn-field-report socket` handler is defined before `Restart vpn-field-report`.

Reason: a socket stop also stops the ingest service that requires it. The next handler starts the ingest again.

Applies to: `ansible/roles/subscription-host/handlers/main.yml`.

#### The ingest is capped at 128M and writes no core dump

The ingest unit has `MemoryMax=128M` and `LimitCORE=0`.

Reason: aggregates live in memory, so the limit stops a runaway process at a fixed size. The loaded ASN table peaks near 65 MB of that limit. A core file would keep cohort tokens and request data on disk.

Applies to: `ansible/roles/subscription-host/templates/vpn-field-report.service.j2`.

### Subscription-host Molecule scenario

#### The mirror uses a local rsync source outside `/tmp`

The scenario sets the mirror source to the colon-free local path `/var/lib/vpn-subscription-mirror-src/`.

Reason: rsync with a colon-free source makes a local copy and ignores the `-e` ssh shell, so the timer-driven pull works in the container without sshd. The source is outside `/tmp` because the fetch unit uses `PrivateTmp=true`.

Applies to: `ansible/roles/subscription-host/molecule/default/vars/main.yml`.

#### The field-report map turns off the network hint explicitly

The scenario sets `subscription_field_report.network_hint.enabled: false`.

Reason: the scenario map replaces the role default as a whole. The hint needs the pinned controller-side dataset, which the scenario does not supply.

Applies to: `ansible/roles/subscription-host/molecule/default/vars/main.yml`.

#### The retirement fixture defers timer writers before it compares bytes

The fixture keeps the mirror and maintenance timers enabled and active for check mode. A runtime drop-in moves their next run beyond the verification window, and the fixture stops the mirror and maintenance services, before it compares exact authority bytes across the retirement transaction.

Reason: a concurrent mirror or maintenance run would change the compared bytes.

Applies to: `ansible/roles/subscription-host/molecule/default/verify.yml`.

## Consequences

A change to these roles must keep each property above, or replace this record with a new decision.

- Snell: a refusal test that goes through `main.yml` sees only `snell-runtime-activation-failed` and can no longer prove the `staging-only` cause.
- Split-hop: a rename of `shop0` to a name that `amneziawg` uses breaks hosts that run both roles. An unconditional tunnel retirement takes down the live tunnel of the paired role. A wider `getent` failure check hides the categorical refusal. Removal of the `Before=` order lets recipient traffic use the uplink at boot.
- Subscription delivery: a non-loopback backend bypasses the rate limit and the audited client address. `openssl x509 -checkhost` in place of `openssl verify` accepts a wrong hostname. A wider CSP admits sources that no recipient page uses.
- Bootstrap: delivery before a durable marker, or delivery after a lost `O_EXCL` race, lets a single-use token deliver twice. A process that accepts a changed consumption directory can replay a consumed token. Tolerance of `EINVAL` on Linux removes the durability boundary.
- Mirror: a credential under `subscription_dir` is deleted by the first pull. A pattern that ends with `$` admits a newline into the fetch script. A pinned ssh option after `ssh_opts` can be overridden. Path-based `rmtree` or a blocking `open` lets a planted symlink or FIFO redirect deletion or stop the publisher.
- Field-report ingest: removal of the deadline, the candidate cap or the stall share lets one client hold the process or use up memory and the series budget. A short-circuit token check leaks which slot matched. A token value in an error reaches the journal. A TCP server constructor fails under `RestrictAddressFamilies=AF_UNIX`.
- Molecule: an ssh source, a source under `/tmp`, an implicit network hint or a timer run during the byte comparison make the scenario fail for fixture reasons, not role regressions.

## Alternatives considered

- `openssl x509 -checkhost` for the hostname check: rejected because it exits with status zero on a mismatch.
- Path-based `shutil.rmtree` for stage cleanup: rejected because it resolves the root through a pathname that a swapped symlink can redirect.
- `TCPServer.__init__` for the field-report server: rejected because it creates an `AF_INET` socket that the unit sandbox refuses.
- `awg0` as the tunnel name: rejected because it collides with the `amneziawg` role.

The comments recorded no other alternatives.

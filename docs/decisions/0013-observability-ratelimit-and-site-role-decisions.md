# 0013 — Observability, rate-limit, probe and site role decisions

> **Status:** Current · **Type:** decision · **Tier:** TACTICAL

Status: Accepted — 2026-12-04

## Context

This record covers seven Ansible roles: `observability_deadman`, `observability_kuma`, `payload_origin`, `policy-ratelimit`, `probe-matrix-target`, `public-site` and `reality-self-steal`. [The tiering decision](0002-role-and-doc-tiering.md) and [`ansible/role-tiers.yml`](../../ansible/role-tiers.yml) classify six of them as TACTICAL and `probe-matrix-target` as RESEARCH. Most decisions below belong to TACTICAL roles, so this record uses the TACTICAL tier. The tier of each role does not change.

Before this record, the decisions below existed only as source comments. The repository comment ban removed those comments. The code that they explained remains. Decisions that a how-to page already records are not repeated here.

## Decision

### Dead-man receiver

#### The role stays off until its own host supplies every pin

`observability_deadman.enabled` defaults to `false`, so the role runs `disable.yml` unless an inventory enables it. `enable.yml` refuses to converge without the pulse TLS server name, the reverse-health URL, the source generation and the reverse-health CA and client certificate fingerprints.

Reason: the receiver must run on a host that is independent of the monitored plane, and only that host's private inputs carry the pins. A receiver with empty pins would be an unpinned or meaningless detector.

Applies to: `ansible/roles/observability_deadman/defaults/main.yml`, `ansible/roles/observability_deadman/tasks/main.yml`, `ansible/roles/observability_deadman/tasks/enable.yml`.

#### The retry delay sleeps through a module alias

The Telegram retry delay calls the module-level `_sleep` alias of `time.sleep`. Production always uses `time.sleep`.

Reason: tests replace `_sleep` to remove the delay. A patch of `time.sleep` would change the whole process, including the receiver threads and other code under test. The alias limits the seam to the retry delay.

Applies to: `ansible/roles/observability_deadman/files/observability-deadman.py` (`_sleep`, `_telegram`).

#### The bot credential never reaches an error

The secondary bot credential goes only into the path of the HTTPS request. No error path includes the endpoint or the exception text: `_telegram` returns only `True` or `False`, and its one raised error, for an invalid event name, carries no endpoint.

Reason: the Telegram API puts the bot token in the URL, and `urllib` exceptions can include the URL. Errors must stay categorical.

Applies to: `ansible/roles/observability_deadman/files/observability-deadman.py` (`_telegram`).

#### A new incident resets the last delivery time

When `tick` starts an incident, it sets `last_delivery_at` to 0 and saves it in the same state write as `incident = true`.

Reason: the incident must be eligible to fire at once. This stays true when another event is in flight, or when the process stops between the health write and the reservation write.

Applies to: `ansible/roles/observability_deadman/files/observability-deadman.py` (`tick`, overdue path).

#### The tick unit has a 60-second start budget

`observability-deadman-tick.service` sets `TimeoutStartSec=60s` as a fail-closed ceiling.

Reason: with the default 5-second request bound (`retry_timeout_seconds`) and two attempts (`retry_attempts`), the worst tick holds two Telegram request and read bounds, one capped retry delay, two reverse-health request bounds and the durable state writes. That fits below 60 seconds. A lower value kills valid ticks. A higher value delays failure detection.

Applies to: `ansible/roles/observability_deadman/templates/observability-deadman-tick.service.j2`, `ansible/roles/observability_deadman/defaults/main.yml`.

### Independent observer (Uptime Kuma)

#### The dead-man receiver does not replace the observer

Uptime Kuma stays the independent observer. The `observability_deadman` role is not a replacement, and it is not ready to deploy.

Reason: the receiver accepts one pulse from the collector and has no state for each node. A node that stops, while the collector still sends its pulse, gives no signal. No current role sends the pulse, the collector role rejects a dead-man configuration, the topology schema accepts only `uptime-kuma`, and the operator command has no `deadman` component. The receiver reports only through Telegram, and Telegram delivery has no accepted receipt. The observer covers each node and the pipeline with separate monitors.

A replacement must detect the loss of each node and of the pipeline from an independent host, and it must have live acceptance before the observer stops.

Applies to: `ansible/roles/observability_kuma/`, `ansible/roles/observability_deadman/`, `contract/observability-topology.schema.json`.

#### The backup manifest is published only by an atomic rename

`publish_manifest` writes and fsyncs the manifest to a `.pending` staging file, renames it to its final name, and then fsyncs the directory.

Reason: a crash can leave a partial staging file. That file is forensic material and must never count as a completed backup.

Applies to: `ansible/roles/observability_kuma/files/observability-kuma-backup.py` (`publish_manifest`).

#### The recovery storage key stays on the controller during preflight

The recovery preflight puts the selected storage key pair only into the environment of its own short-lived controller process, for the `StorageAuthority` check.

Reason: the remote host receives nothing until the provider confirms that the key is limited to the dedicated bucket, prefix and capability set.

Applies to: `ansible/roles/observability_kuma/files/observability-kuma-recovery-preflight.py`.

#### SHA-1 is only the provider's upload checksum

`hashlib.sha1(usedforsecurity=False)` computes only the checksum that the storage provider's upload API requires.

Reason: recovery integrity depends on the SHA-256 manifests and age encryption. SHA-1 is not a security control here.

Applies to: `ansible/roles/observability_kuma/files/observability-kuma-recovery.py` (`deliver`).

#### The push freshness clock is wall start plus monotonic elapsed time

`run` measures freshness as the wall time at start plus the monotonic time that has elapsed since then.

Reason: freshness then includes request delays and CPU-quota delays, but it does not follow wall-clock jumps.

Applies to: `ansible/roles/observability_kuma/files/observability-push.py` (`run`).

#### The push producer takes only its kind on argv

The producer accepts only the non-secret kind (`node`, `pipeline` or `delivery`) as its argument. The push token, CA and configuration arrive as systemd credentials.

Reason: other processes can read argv. systemd runs one instance of each unit at a time, so the per-kind state file needs no extra lock.

Applies to: `ansible/roles/observability_kuma/files/observability-push.py` (`main`).

#### Host jobs run as root with narrow capability sets

Each observer unit runs as `User=root` and holds only the capabilities its job needs:

- `observability-kuma.service` runs the Docker client as root with an empty capability bounding set. The container runs as UID 1000 with `--cap-drop ALL`, `no-new-privileges` and no host runtime socket.
- `observability-kuma-backup.service` is a host-management job. It stops and starts its own container and reads the root-private data directory, with `CAP_DAC_READ_SEARCH` only.
- `observability-kuma-recovery.service` reads only its own root-private backups and its isolated restore workspace. It has an empty capability bounding set, because root ownership of those paths needs the root UID, not capabilities.
- `observability-kuma-restore@.service` holds exactly `CAP_CHOWN` and `CAP_DAC_READ_SEARCH` (bits 0 and 2) in its effective, permitted and bounding sets. Restore must change the owner of the extracted tree and read root-private backups. It deliberately has no `CAP_DAC_OVERRIDE`.

Reason: Docker client access and the root-owned paths need the root UID. The application and the jobs must not hold capabilities, or the Docker socket, beyond that need.

Applies to: `ansible/roles/observability_kuma/templates/observability-kuma.service.j2`, `ansible/roles/observability_kuma/templates/observability-kuma-backup.service.j2`, `ansible/roles/observability_kuma/templates/observability-kuma-recovery.service.j2`, `ansible/roles/observability_kuma/templates/observability-kuma-restore@.service.j2`, `ansible/roles/observability_kuma/molecule/runtime/restore-capabilities.py`.

#### A hybrid backup recipient needs a host age that can encrypt to it

When the backup recipient is an `age1pq1` hybrid recipient, the role encrypts a test input to it with the host `age` before it converges.

Reason: `age` before 1.3.0 cannot encrypt to a hybrid recipient; it reads `age1pq1` as a plugin recipient. Without the check, the scheduled backup fails later without a visible cause.

Applies to: `ansible/roles/observability_kuma/tasks/main.yml` (task "Require the host age to encrypt to a hybrid backup recipient").

#### The observer vhost ignores shared real-IP trust

The observer vhost sets `set_real_ip_from unix:` and `real_ip_recursive off`, which overrides any shared proxy trust.

Reason: the allow list of this TCP-only vhost depends on the true source address. It must never accept an address that the trusted-forwarder policy of another site rewrote.

Applies to: `ansible/roles/observability_kuma/templates/observability-kuma.conf.j2`.

### Payload origin Molecule scenario

#### The self-signed test anchor carries key usage

The test certificate adds `keyUsage=critical,digitalSignature,keyCertSign` and `extendedKeyUsage=serverAuth`.

Reason: Python 3.13 default contexts verify with `VERIFY_X509_STRICT`, which refuses a self-signed trust anchor without key usage.

Applies to: `ansible/roles/payload_origin/molecule/default/prepare.yml`.

#### The 413 check sends headers only

For an oversized body, the verify request sends the `Content-Length` header and no body.

Reason: nginx must refuse on the declared length before any body arrives.

Applies to: `ansible/roles/payload_origin/molecule/default/verify.yml` (`request`, case `too_large`).

#### A curl task proves the HTTP/2 path

A separate `curl --http2` task posts the canonical body and compares the echo.

Reason: live probes negotiate h2 through ALPN, and Python `http.client` speaks only HTTP/1.1.

Applies to: `ansible/roles/payload_origin/molecule/default/verify.yml` (task "Post the canonical body over HTTP/2 with curl").

### Policy rate limiter

#### The firewall converges before policy-ratelimit

`site.yml` runs the `firewall` role before `policy-ratelimit`. The order comes from `site.yml`, not from meta dependencies. `tasks/enable.yml` fails closed when the sets do not exist.

Reason: the daemon adds offending addresses to the nftables sets `policy_offenders` and `policy_offenders6` through `nft`. The firewall template creates those sets only when `vpn.enable_policy_ratelimit` is true. If the rate limiter converged first, the sets would not exist and bans would fail.

Applies to: `ansible/roles/policy-ratelimit/tasks/enable.yml`, `ansible/playbooks/site.yml`, `ansible/roles/firewall/templates/nftables.conf.j2`.

#### A VLESS rejection match needs a space on both sides

`REJECT_RE` matches the access status word `rejected` only with a space or a line boundary on both sides.

Reason: the word comes from the Xray `AccessRejected` status. Without the bounds, `rejected` inside an email address or a host name in the destination text counts as an event and can ban a client wrongly.

Applies to: `ansible/roles/policy-ratelimit/templates/policy-ratelimit.py.j2` (`REJECT_RE`).

#### Management sources are never banned

`MANAGEMENT_NETWORKS` exempts RFC 1918 ranges, `100.64.0.0/10`, the Tailnet ULA `fd7a:115c:a1e0::/48`, `allowed_ssh_cidrs` and the `tailnet_management` `approved_sources`.

Reason: a VPN client that shares the egress address of the operator must not be able to start a ban that cuts the operator's public SSH. This matches the `ignoreip` setting of fail2ban.

Applies to: `ansible/roles/policy-ratelimit/templates/policy-ratelimit.py.j2` (`MANAGEMENT_NETWORKS`, `is_exempt_ip`).

#### Source history stays in last-observation order

The per-source history is an `OrderedDict` in order of the last counted event: `observe` calls `move_to_end` for each event it records. `expire` removes entries from the front and stops at the first source whose last event is still inside the window.

Reason: idle expiry then costs only the number of expired sources, not a full scan. Without `move_to_end`, a live source at the front stops expiry, and expired sources behind it keep their capacity slots.

Applies to: `ansible/roles/policy-ratelimit/templates/policy-ratelimit.py.j2` (`RateLimiter.expire`, `RateLimiter.observe`).

#### The daemon runs as root bounded to CAP_NET_ADMIN

The unit runs as root with `CapabilityBoundingSet` and `AmbientCapabilities` set to `CAP_NET_ADMIN`, and `SystemCallFilter=@system-service` minus `@privileged @resources`.

Reason: `nft` needs `CAP_NET_ADMIN`. The daemon is small. Root avoids privilege-transition machinery that would widen the seccomp surface beyond `@system-service`.

Applies to: `ansible/roles/policy-ratelimit/templates/policy-ratelimit.service.j2`.

### Probe matrix target

#### The probe TLS key is staged by a no_log set_fact

The probe TLS certificate and key go into `_probe_matrix_nginx_files` through a `set_fact` task with `no_log: true`. The `include_role` call receives only a reference to that fact, never the key content as an inline variable.

Reason: `include_role` variables have no `no_log`, so verbose and failure output can print them. `tests/unit/test_probe_matrix_provisioning.py` requires `no_log: true` and `diff: false` on every task that reads `key_pem`, except an assert.

Applies to: `ansible/roles/probe-matrix-target/tasks/enable.yml`.

### Public site publisher

#### The Molecule scenario stays offline and exact

- The controller-side bundle build in converge uses `changed_when: false`. `scripts/public_site.py build` is reproducible, so a second converge writes the same bytes, and a reported change would fail the idempotence check.
- Verify checks the `public-site-live@` units with `systemd-analyze verify` and checks that the timer is enabled. It never starts the live refresh, because the refresh fetches public sources over the network.
- The negative read test fails unless `cat` exits with exactly 1. `cat` exits 1 for a refused read; any other code means that `setpriv` or the command did not run, which would otherwise pass as a false denial.

Applies to: `ansible/roles/public-site/molecule/default/converge.yml`, `ansible/roles/public-site/molecule/default/verify.yml`.

#### Retirement stops the publisher service and removes the timer stamp

On retirement the role stops and disables `public-site-publish.timer`, but only stops `public-site-publish.service`. It also removes `/var/lib/systemd/timers/stamp-public-site-publish.timer`.

Reason: the service has no `[Install]` section and only its timer starts it, so a disable does nothing. systemd creates the stamp because the timer uses `Persistent=true`. A stamp left on the host gives a later reinstall a stale last-run time.

Applies to: `ansible/roles/public-site/tasks/absent.yml`.

#### Check mode skips delivery into predicted directories

The copy tasks run in check mode only when no directory task reported a change (`_public_site_can_deliver`).

Reason: a check-mode copy into a directory that exists only as a prediction fails.

Applies to: `ansible/roles/public-site/tasks/enable.yml`.

#### A changed timer unit restarts the timer

The role restarts `public-site-publish.timer` when the unit files changed, and only starts it otherwise.

Reason: systemd applies a changed timer schedule only after the timer restarts.

Applies to: `ansible/roles/public-site/tasks/enable.yml` (task "Enable the public site publisher timer").

#### The live page fact describes only the current run

`public_site_live` is reset to `{}` before the role reads the `live.json` of each bundle.

Reason: a bundle that dropped its page must lose its entry, so that `live-retire.yml` removes that page.

Applies to: `ansible/roles/public-site/tasks/main.yml` (task "Start with no live page").

#### A live page name is a plain HTML file name

The live page name must match `^[a-z0-9-]+[.]html$` and must not be `404.html`.

Reason: the name comes from the bundle-supplied `live.json`, and the vhost roles put it into nginx location names and node file system paths. A free name allows configuration injection or path traversal. `404.html` is the site error page.

Applies to: `ansible/roles/public-site/tasks/main.yml` (task "Refuse a live page that is not a plain file name").

#### The publisher stops while replaced bundles are removed

`retire.yml` stops the publisher timer and service before it removes replaced bundle directories, and starts the timer after.

Reason: a timer run that extracts a bundle during its removal creates it again.

Applies to: `ansible/roles/public-site/tasks/retire.yml`.

#### The live refresh timer has jitter

The live refresh runs first 5 minutes after activation (`OnActiveSec=5min`), then every 6 hours (`OnUnitActiveSec=6h`), with `RandomizedDelaySec=30min`.

Reason: without jitter, a fleet polls its sources in step, which is a traffic pattern that correlates the nodes.

Applies to: `ansible/roles/public-site/templates/public-site-live@.timer.j2`.

### REALITY self-steal target

#### Role Molecule scenarios set the listener ports

Both role Molecule scenarios set `xray_port`, `xray_fallback_port` and `nginx_xhttp_port` in their play variables.

Reason: role Molecule scenarios do not load `ansible/group_vars/all.yml`, where the port defaults live. The listener contract checks would otherwise see undefined ports.

Applies to: `ansible/roles/reality-self-steal/molecule/default/converge.yml`, `ansible/roles/reality-self-steal/molecule/disabled/converge.yml`.

#### worker_rlimit_nofile is twice worker_connections

The role sets `worker_rlimit_nofile` to twice `reality_self_steal_worker_connections`.

Reason: each connection needs one client socket and one descriptor for the served file.

Applies to: `ansible/roles/reality-self-steal/tasks/configure.yml` (task "Raise the worker file limit in the main configuration").

#### The opt-in TCP/80 servers log nothing

The opt-in public TCP/80 servers, the redirect for the owned hostname and the `default_server` site, set `access_log off` and `error_log /dev/null crit`.

Reason: a client can send any bearer path over plain HTTP. A request log there could keep bearer secrets.

Applies to: `ansible/roles/reality-self-steal/templates/site.conf.j2`.

## Consequences

- The dead-man role must stay disabled by default and refuse to converge without its pins. The receiver must keep the bot credential out of every log and error, and must keep the tick budget above its worst case. A change to `retry_attempts`, `retry_timeout_seconds` or the reverse-health bound needs a new check of `TimeoutStartSec`.
- The incident start must keep `last_delivery_at = 0` in the same write as `incident = true`, or a crash can delay the first alert by a full reminder interval.
- The Kuma backup must publish a manifest only by rename after fsync. A reader that accepts a `.pending` file can restore a partial backup.
- The recovery preflight must confirm the storage grant before any host receives the key. SHA-1 must stay limited to the provider checksum.
- The push producer must keep secrets off argv and keep its monotonic clock.
- No observer unit may gain `CAP_DAC_OVERRIDE` or the Docker socket inside the container. The restore capability test fails when the restore unit set changes.
- The observer vhost must keep its own real-IP settings. A shared trust policy would let another site's forwarder bypass the allow list.
- The firewall must converge before `policy-ratelimit`. The rejection match must keep its space bounds, the management exemptions must keep the operator's SSH sources, and the source history must keep last-observation order.
- Key material in `probe-matrix-target` must stay in `no_log` facts. The provisioning test fails when a task that reads `key_pem` loses `no_log` or `diff: false`.
- The public site live page name must stay a plain file name. Retirement must remove the timer stamp, and removal of replaced bundles must keep the publisher stopped until it ends.
- The `sshd -T` parser must keep its case normalization, or SSH admission fails on one OpenSSH generation.
- The self-steal TCP/80 servers must not gain request logs.

## Alternatives considered

- Patching `time.sleep` in tests: rejected, because it changes the receiver threads and other code under test.
- Root with extra privilege-transition machinery for `policy-ratelimit`: rejected, because it widens the seccomp surface beyond `@system-service`.
- Meta dependencies for the firewall and `policy-ratelimit` order: not used; `site.yml` owns the order.
- Python `http.client` for the HTTP/2 check: rejected, because it speaks only HTTP/1.1.
- Disabling `public-site-publish.service` on retirement: not used, because the service has no `[Install]` section.

The comments recorded no other alternatives.

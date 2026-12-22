# 0011 — Transport frontend and sensor role decisions

> **Status:** Current · **Type:** decision · **Tier:** CORE

Status: Accepted — 2026-12-04

## Context

This record covers eight Ansible roles: `geodata`, `honeypot`, `hysteria`, `hysteria-realm`, `liveness-sentinel`, `monitoring`, `naive` and `nginx-xhttp`. Most decisions below belong to `geodata`, `hysteria`, `monitoring` and `nginx-xhttp`. These four roles are CORE in [the tiering decision](0002-role-and-doc-tiering.md) and in `ansible/role-tiers.yml`, so this record uses the CORE tier. `honeypot` and `naive` are TACTICAL. `hysteria-realm` and `liveness-sentinel` are RESEARCH.

Before this record, the decisions below existed only as source comments. The repository comment ban removed those comments. The code that they explained remains. Decisions that [the subscription plane reference](../reference/subscription-plane.md) or [the testing reference](../reference/testing.md) already records are not repeated here.

## Decision

### geodata

#### The Molecule scenario tests paired publication with local fixtures

`prepare.yml` seeds immutable source fixtures in `/var/lib/molecule-geodata-source`. The converge publishes them with the curl-backed publisher and verifies their SHA256 pins. `verify.yml` then deletes the outputs and starts the installed refresh service, which must download the fixtures again inside its systemd sandbox. The converge disables `enable_xray_reality`, `enable_nginx_xhttp` and `enable_hysteria`, so the scenario exercises only paired-byte publication. The transport runtime acceptance lab (`tests/integration/transport_runtime_acceptance/`, `tests/unit/test_transport_runtime_acceptance_native.py`) covers the protected native adoption of geodata by Xray with real runtimes.

Reason: the refresh unit runs with `PrivateTmp=true` and `ProtectSystem=strict`, so fixtures under `/tmp` are not visible to it. Fixtures inside `geodata.install_dir` would be overwritten by the outputs, and then `verify.yml` could not delete the outputs and require a real download whose hash matches the fixture. An enabled protected frontend sends publication through native consumer acceptance, which this container lane cannot run.

Applies to: `ansible/roles/geodata/molecule/default/prepare.yml`, `ansible/roles/geodata/molecule/default/converge.yml`, `ansible/roles/geodata/molecule/default/verify.yml`.

#### The refresh unit gets frontend admission authority only with a protected frontend

When Xray REALITY or nginx XHTTP is enabled, the refresh unit adds `ReadWritePaths=-<xray_log_dir>` and sets `CapabilityBoundingSet=CAP_SYS_PTRACE CAP_DAC_OVERRIDE CAP_NET_ADMIN`, and no other capability.

Reason: the exact native Xray parser that acceptance runs opens the log file that the frontend declares. Under `ProtectSystem=strict` it fails without write access. The `-` prefix accepts an absent directory. Runtime admission inspects the executable and log authority of the frontend service UID: process inspection needs `CAP_SYS_PTRACE` and reads of files that another UID owns need `CAP_DAC_OVERRIDE`. It also verifies kernel network policy, which needs `CAP_NET_ADMIN`.

Applies to: `ansible/roles/geodata/templates/vpn-geodata-refresh.service.j2`.

### honeypot

#### Each connection has one absolute monotonic deadline

`_handle` computes `deadline = time.monotonic() + CONNECTION_DEADLINE_SECONDS` at accept time (`honeypot.connection_deadline_seconds`, default 10). Each `recv` timeout is the remaining budget.

Reason: a per-`recv` socket timeout restarts on every delivered chunk. A slow reader that sends one byte per interval could then hold one of the `max_concurrent_connections` worker slots (default 64) without limit. A monotonic clock does not move with wall-clock adjustments.

Applies to: `ansible/roles/honeypot/templates/honeypot.py.j2`.

#### The unique-IP and unique-SNI sets are capped

The sets stop growing at `honeypot.unique_sets_max` (default 50000).

Reason: a mass scan would otherwise grow memory without limit. The cap follows the same rule as the bounded 60-entry `_recent_minutes` deque.

Applies to: `ansible/roles/honeypot/templates/honeypot.py.j2`.

#### Client resets are not input errors

A `ConnectionError` or a socket timeout during `recv` is ignored. Other exceptions call `_record_input_error`.

Reason: scanners often send RST or abort the connection. If resets counted, the input-error metric would follow scan volume instead of real producer faults.

Applies to: `ansible/roles/honeypot/templates/honeypot.py.j2`.

### hysteria

#### The runtime release identity is a role default

`hysteria_runtime_release_version` and `hysteria_release_urls` are role defaults, not secret inputs. Molecule overrides them to supply deterministic local artifacts.

Reason: the version and digest pins come from the `hysteria` secrets contract. The release identity names the exact stable source rebuilt with a fixed Go toolchain, so it is immutable and is not an operator choice. The override is the one narrow test seam.

Applies to: `ansible/roles/hysteria/defaults/main.yml`.

#### Salamander obfuscation stays off unless vanilla Hysteria2 is classified

`hysteria.salamander_enabled` defaults to false. Enable it only on a path where a flow classifier identifies vanilla Hysteria2.

Reason: Salamander replaces a vanilla HTTP/3 fingerprint with a high-entropy UDP fingerprint. A high-entropy UDP flow can itself be a classifier signal.

Applies to: `ansible/roles/hysteria/templates/config.yaml.j2`.

#### The server unit reuses proven hardening profiles

`hysteria-server.service` sets `RestrictAddressFamilies=AF_UNIX AF_INET AF_INET6 AF_NETLINK`, the same set as `xray.service`. It sets `SystemCallFilter=@system-service` and `SystemCallFilter=~@privileged @resources`, the same filter as the `hysteria-realm` and `xray` units.

Reason: the address family set denies packet, raw and other unusual socket families and keeps the families the runtime needs. The `hysteria-realm` unit already runs a Go QUIC server (sing-box) under the same system call filter, so the filter is known to be compatible.

Applies to: `ansible/roles/hysteria/templates/hysteria-server.service.j2`.

#### The masquerade tree check reads the served generation

The last path of the directory `stat` loop ends in `/.`. With `follow: false`, this inspects the generation directory behind the `current` symlink and not the symlink itself. The Molecule refusal case changes only the mode of the published page, and it restores the mode before the next upgrade step.

Reason: the Hysteria file masquerade follows every link below the tree and serves any file that the `hysteria` user can read. Any writer other than `public-site` could therefore expose arbitrary readable files to probers. The role rescue reports every frontend refusal with the same message, `Protected frontend candidate was refused`, so the test changes one input to make the assertion attributable.

Applies to: `ansible/roles/hysteria/tasks/enable.yml`, `ansible/roles/hysteria/molecule/default/verify.yml`.

#### The Traffic Stats API secret is node-local

The role generates the secret on the node with `O_EXCL`, `O_NOFOLLOW` and mode 0600, owned by root. The secret exists only in that file and in the rendered config. It has no SOPS key and no controller-side file. In check mode, when the file does not exist yet, the fact takes a fixed placeholder value.

Reason: a loopback-only aggregate API does not need fleet-managed credentials. A node-local secret is not distributed and stays out of Git and controller state. Check mode on a fresh node cannot create the file; the placeholder lets the rendered config predict a change instead of failing.

Applies to: `ansible/roles/hysteria/tasks/traffic-stats-secret.yml`.

#### The traffic exporter ignores proxy settings

`fetch` builds its opener with `urllib.request.ProxyHandler({})`, so `HTTP_PROXY` and `HTTPS_PROXY` have no effect.

Reason: the request carries the Traffic Stats API secret in the `Authorization` header and must stay on `127.0.0.1`. A proxy from the environment would send the secret off the host.

Applies to: `ansible/roles/hysteria/files/hysteria-traffic-exporter.py`.

#### The traffic exporter reconciles outside the frontend rescue

`tasks/main.yml` imports `traffic-exporter.yml` after the frontend `block`/`rescue`, not inside it.

Reason: an exporter failure must not report `Protected frontend candidate was refused` or start accepted-generation recovery of the frontend.

Applies to: `ansible/roles/hysteria/tasks/main.yml`.

#### Exporters use `Requisite=` on their frontend

The traffic exporter declares `Requisite=hysteria-server.service`. The monitoring Xray stats exporter declares `Requisite=xray.service`. Neither uses `Requires=`.

Reason: with `Requires=`, a timer run would start a frontend that an operator stopped on purpose. With `Requisite=`, the run fails instead.

Applies to: `ansible/roles/hysteria/templates/hysteria-traffic-exporter.service.j2`, `ansible/roles/monitoring/templates/xray-stats-exporter.service.j2`.

#### The traffic exporter unit disables core dumps

The unit sets `LimitCORE=0`.

Reason: a core dump would write the Traffic Stats API secret to disk.

Applies to: `ansible/roles/hysteria/templates/hysteria-traffic-exporter.service.j2`.

#### The textfile directory is optional at unit start

The unit lists the textfile directory with the `-` prefix in `ReadWritePaths`.

Reason: the `monitoring` role creates the directory later in site order. Without the prefix, systemd refuses to start the unit while the directory is absent. With it, the unit starts, the exporter cannot write its output, and the run still fails closed until the directory exists.

Applies to: `ansible/roles/hysteria/templates/hysteria-traffic-exporter.service.j2`.

### hysteria-realm

#### The realm SNI defaults to the nginx XHTTP server name

`hysteria_realm.sni` defaults to `nginx_xhttp.server_name`. Override it only when the operator gives the realm service its own hostname.

Reason: the operator supplies one certificate pair to nginx XHTTP and Hysteria, and with `share_hysteria_tls` the realm service reuses the Hysteria pair. One hostname keeps one TLS identity for clients across the three frontends, and the default SNI names the certificate that the shared pair carries.

Applies to: `ansible/roles/hysteria-realm/defaults/main.yml`, `ansible/roles/hysteria-realm/templates/config.json.j2`.

#### Molecule uses a local deterministic archive and static verification

The default scenario builds a deterministic sing-box archive with a stub binary, serves it through `file://`, and pins its real SHA256 in `hysteria_realm_secrets`. It sets `share_hysteria_tls: false` and supplies stub PEM content in `hysteria.cert_pem` and `hysteria.key_pem`, which the role writes to its own TLS paths. `verify.yml` asserts only presence, ownership, mode and content shape of rendered files.

Reason: Molecule containers have no egress to upstream releases. The local archive still lets `runtime-release` exercise download, extraction and receipt. Disabled TLS sharing removes the assumption that the `hysteria` role has run. The stub binary cannot speak the realm protocol, so Molecule cannot check the protocol.

Applies to: `ansible/roles/hysteria-realm/molecule/default/converge.yml`, `ansible/roles/hysteria-realm/molecule/default/verify.yml`.

### liveness-sentinel

#### Installer output is parsed only after success

The AWG build task evaluates `changed_when` as `rc == 0` before `from_json` on stdout.

Reason: the stdout of a failed run is not JSON. Parsing it raises a JSON error that hides the failure of the installer.

Applies to: `ansible/roles/liveness-sentinel/tasks/awg.yml`.

### monitoring

#### The TCP stall exporter parses `ss` defensively

- `classify` drops a leading non-numeric token before it parses the queue columns. Reason: some `ss` versions print the State column even with a state filter.
- A socket counts as `unacked` only when both `lastack` and `lastsnd` reach the stall threshold. Reason: an idle tunnel that just sent data has unacknowledged data and an old `lastack` for about one RTT. A check of `lastack` alone reports false stalls.
- When one port is assigned to two listener classes, the run raises a collection error and publishes the failure metric. Reason: one port serves one protocol only. A guess would mislabel the stall counts.

Applies to: `ansible/roles/monitoring/files/tcp-stall-exporter.py`.

### naive

#### The authority digest is checked again after restart

After restart and TLS readiness, `naive_activate.py` computes the combined digest of the binary, unit, config, certificate and key files again. It writes the receipt only when the digest equals the expected fingerprint.

Reason: an external change to these bytes during the restart must not be acknowledged as the expected authority.

Applies to: `ansible/roles/naive/files/naive_activate.py`.

### nginx-xhttp public TLS

#### Certificate validation uses the captured bytes

Public TLS activation copies the certificate and key bytes that it read into a private temporary directory. It validates those copies, not the live Certbot lineage paths, and publishes the same bytes. Certificate recovery calls `request(config)` only as its check of the trusted live Certbot pair and discards the result; no other pair check follows.

Reason: Certbot can change its lineage at the same time. Validation of the live paths could approve bytes that differ from the published bytes. If recovery removes or bypasses the `request(config)` call, it loses its live-pair verification.

Applies to: `ansible/roles/nginx-xhttp/files/activate_public_tls.py`.

#### The Certbot issuer runs as a PID1 transient unit

Issuance runs through `systemd-run` as a separate transient oneshot unit that PID1 starts. It does not run as a child of the coordinator.

Reason: PID1 gives the issuer its own sandbox, with an empty capability set and a separate read-only view of the nginx authority. That sandbox does not depend on the namespace or the capabilities of the coordinator.

Applies to: `ansible/roles/nginx-xhttp/files/activate_public_tls.py`.

### nginx-xhttp model news and routing list refreshers

#### Model news refreshes do not link the fleet

The refresher sends the generic User-Agent `model-news-refresh/1` and never the site name. The timer starts 5 minutes after activation, then runs every 6 hours with `RandomizedDelaySec=30min`.

Reason: with the site name, the logs of third-party sources would tie every node to its public site and let an observer cluster the fleet. Without jitter, the nodes would poll the sources at the same time, which is a correlatable pattern.

Applies to: `ansible/roles/nginx-xhttp/files/model-news/refresh_model_news.py`, `ansible/roles/nginx-xhttp/templates/model-news.timer.j2`.

#### Redirects to non-global addresses are refused

The refresher resolves each redirect target and refuses it unless every resolved address is globally routable. The unit `IPAddressDeny` lists link-local, RFC 1918, `100.64.0.0/10` and `fc00::/7` but not loopback.

Reason: an upstream source must not steer the node to loopback, private or Tailnet services. The DNS stub listens on loopback, so `IPAddressDeny` cannot deny loopback without breaking name resolution. The redirect check covers loopback instead.

Applies to: `ansible/roles/nginx-xhttp/files/model-news/refresh_model_news.py`, `ansible/roles/nginx-xhttp/templates/model-news.service.j2`.

#### A wall-clock alarm bounds each source fetch

`fetch` sets a `SIGALRM` interval timer of `TIMEOUT` (20 seconds) around the whole request.

Reason: the socket timeout bounds only inactivity. A trickled body or slow name resolution could stall without limit. The alarm bounds resolution, connection and body together.

Applies to: `ansible/roles/nginx-xhttp/files/model-news/refresh_model_news.py`.

#### Refreshers remove the leftovers of a killed run at start

`write_atomic` removes every `.news-*` temporary file in the state directory before it writes. `publish` removes every `.stage-*` directory before it stages a new generation.

Reason: a run killed at its timeout cannot clean up. Each service is the only writer of its directory, so the removal cannot race another writer.

Applies to: `ansible/roles/nginx-xhttp/files/model-news/refresh_model_news.py`, `ansible/roles/nginx-xhttp/files/routing_lists_refresh.py`.

#### Model news unit lifecycle

- Retirement stops `model-news.service` and does not disable it. Reason: the service unit has no `[Install]` section, so only the timer is disabled.
- Converge restarts the timer, not only starts it, when its units changed. Reason: a changed timer schedule applies only after the timer restarts.

Applies to: `ansible/roles/nginx-xhttp/tasks/model-news-absent.yml`, `ansible/roles/nginx-xhttp/tasks/model-news.yml`.

#### Routing list feeds with unbounded or ambiguous entries are refused

- An entry with protobuf field 3 (inverse match) set refuses the feed with `feed-unbounded-rule`. Reason: inverse match makes a list that looks clean match every other address, which routes unbounded traffic direct.
- A list with a repeated tag refuses the feed. Reason: a client can resolve a different duplicate than the one that the refresher admitted, which bypasses admission.

Applies to: `ansible/roles/nginx-xhttp/files/routing_lists_refresh.py`.

#### Only literal local direct rules are exempt from the size limits

`LOCAL_NAMES` and `LOCAL_RANGES` apply to rules that the operator writes in `DirectSites` and `DirectIp`. An entry from a feed tag gets no exemption, and every rule still goes through the canary checks.

Reason: an operator profile must keep loopback, link-local, multicast, shared-address and private destinations out of the tunnel, and those rules are wider than the limits for public destinations. A first version exempted only RFC 1918 and `fc00::/7`; it refused a working profile, and the served lists stopped refreshing.

Applies to: `ansible/roles/nginx-xhttp/files/routing_lists_refresh.py`.

#### The deny-file cap equals the destination filter limit

The refresher downloads destination filter deny files with a 32 MiB cap (`BLOCK_MAX_BYTES`).

Reason: the server-side destination filter admits deny files up to 32 MiB ([transport egress reference](../reference/transport-egress.md)). Both sides must use the same limit. Change them together.

Applies to: `ansible/roles/nginx-xhttp/files/routing_lists_refresh.py`.

#### The publication stamp only grows

The publication stamp is `max(now, previous published + 1)`. The published profile sets `LastUpdated` to this stamp.

Reason: the client reloads the lists only when `LastUpdated` grows. The stamp must grow also after a backward clock step.

Applies to: `ansible/roles/nginx-xhttp/files/routing_lists_refresh.py`.

#### Old token links are removed after the switch

After the new token link is in place, `publish` removes every other token symlink in the root.

Reason: a rotated token must stop resolving as soon as the new token is live.

Applies to: `ansible/roles/nginx-xhttp/files/routing_lists_refresh.py`.

#### Generation permissions come from the setgid root and the unit UMask

`/var/lib/vpn-routing-lists` is `vpn-routing-lists:www-data` with mode 2750. The refresher writes generations without explicit `chmod` or `chown`. The unit sets `UMask=0027`.

Reason: the setgid bit gives each generation the nginx group, and the UMask removes access for others. Only nginx's group can read the generations.

Applies to: `ansible/roles/nginx-xhttp/tasks/routing-lists.yml`, `ansible/roles/nginx-xhttp/files/routing_lists_refresh.py`.

#### A policy change starts a refresh at deploy

Deploy starts `vpn-routing-lists.service` with `no_block` after a policy change.

Reason: a rotated token or a new policy must not wait for the daily timer run.

Applies to: `ansible/roles/nginx-xhttp/tasks/routing-lists.yml`.

### nginx-xhttp transaction helper

#### Adoption counts only current workers

Worker discovery counts only processes whose cmdline is exactly `nginx: worker process`. When no previous master exists (a start, not a reload), an unreadable master or worker pool reads as not ready until the deadline; during a reload, it fails.

Reason: after a reload, old workers that shut down gracefully stay alive but must not acknowledge adoption of the new configuration. With `Type=simple`, systemd acknowledges the start before exec and worker initialization. No receipt is written until one trusted worker generation is stable.

Applies to: `ansible/roles/nginx-xhttp/files/nginx_transaction.py`.

#### Compensation restores unit state in a fixed order

- When the restored unit file state is `not-found`, the helper runs `systemctl reset-failed` for that unit only. Reason: removal of the unit after the stop removes the new service graph, but a runtime failed record can remain. Only the newly absent record of this transaction is cleared.
- Compensation disables a newly published unit while its file still exists, then restores the files. Reason: removal of the unit file first can leave dangling boot `Wants` links that `UnitFileState=not-found` does not show.
- After the prior authority is restored, compensation of a unit that was active before runs `reset-failed` and exactly one restart. Reason: the start-limit latch of the failed candidate would block recovery, but the `StartLimit` policy itself must never be weakened.
- Compensation and crash recovery share one restore function. It skips the stop only for a unit that systemd does not know and that does not run. Reason: `systemctl stop` refuses an unknown unit, so a kill before the first write of a new unit would otherwise block every later run.

Applies to: `ansible/roles/nginx-xhttp/files/nginx_transaction.py`.

#### Paths are validated where they are used

- Relative symlink targets in the prior snapshot are normalized only in the validation copy. The captured spelling is kept for restoration. Reason: restoration must reproduce the exact original link text, and validation must confine the lexical destination under the same owned roots as a desired link.
- Writes into a staged root replace a copied symlink and do not follow it. Reason: a write through a copied symlink could land outside the candidate tree.
- Release pruning runs `expand_release_prune` over the whole bounded namespace again before it removes a directory. Reason: deletion must act only on a namespace revalidated at deletion time, not on an earlier snapshot.

Applies to: `ansible/roles/nginx-xhttp/files/nginx_transaction.py`.

#### Site journal admission

- After `begin`, the site journal admits the witnessed packaged default enabled-site link as an allowed state and keeps the original absence for rollback. No other path that a package creates is adopted. Reason: the nginx package install with suppressed autostart can create this exact distribution link after the site transaction began.
- The site journal always allows an absent receipt for each owner. Reason: an inactive one-shot retirement can remove its receipt after publication.
- Check-mode site admission runs `validate_receipt` and `verify_witnesses` exactly as `begin` does. Reason: a dry run must refuse the same receipts that a real `begin` refuses.

Applies to: `ansible/roles/nginx-xhttp/files/nginx_transaction.py`.

## Consequences

A change to these roles must keep each property above. If it removes one, these failures return:

- geodata: fixtures in `/tmp` or `install_dir` make the Molecule hash proof vacuous or invisible to the unit; a missing capability or log path makes protected acceptance fail on real hosts.
- honeypot: a per-`recv` timeout lets slow readers exhaust worker slots; uncapped sets grow memory under scans; counted resets make the input-error metric useless.
- hysteria: an enabled-by-default Salamander adds a high-entropy fingerprint; a foreign-writable masquerade tree exposes host files; a proxied or core-dumped exporter leaks the Traffic Stats secret; an exporter inside the frontend rescue triggers false frontend recovery; `Requires=` restarts a frontend that was stopped on purpose.
- hysteria-realm: a default SNI other than the nginx XHTTP server name splits the client TLS identity and no longer names the shared certificate.
- monitoring: looser `ss` parsing reports false stalls or mislabels listeners.
- naive: a missing post-restart digest check acknowledges bytes that changed during the restart.
- nginx-xhttp public TLS: validation of live lineage paths opens a time-of-check to time-of-use gap; an issuer in the coordinator process loses its separate sandbox.
- nginx-xhttp refreshers: a site-named User-Agent or unjittered timer links the fleet; a loopback redirect reaches local services; a missing alarm stalls the unit; a non-growing stamp leaves clients on old lists; a retained token link keeps a rotated token valid; a cap that differs from the destination filter admits deny files that the server refuses.
- nginx transaction helper: counting old workers acknowledges unadopted configuration; a different compensation order leaves dangling boot links or a latched unit; validation on a different path than the one used lets a write escape its owned roots; a check mode that differs from `begin` predicts success for a deploy that refuses.

Tests that exercise these paths must keep the same narrow inputs. The geodata and hysteria-realm Molecule scenarios do not prove live upstream releases, an active Xray daemon or the realm protocol; those stay in the acceptance lab, staging and live checks.

## Alternatives considered

- Per-`recv` socket timeouts in the honeypot: rejected, because each delivered chunk restarts the timeout.
- `Requires=` on the frontend unit for exporters: rejected, because a timer run would start a frontend that was stopped on purpose.
- A SOPS key or controller-side file for the Traffic Stats secret: rejected, because a loopback-only aggregate API does not need fleet-managed credentials.
- Validation of the live Certbot lineage paths: rejected, because Certbot can change the lineage between validation and publication.
- Certbot as a child process of the coordinator: rejected, because the issuer then shares the namespace and capabilities of the coordinator.
- Loopback in the model news `IPAddressDeny`: rejected, because it breaks name resolution through the loopback DNS stub.
- The socket timeout alone for source fetches: rejected, because it bounds only inactivity.
- A weaker `StartLimit` policy for recovery: rejected; recovery runs `reset-failed` and one restart instead.

The comments recorded no other alternatives.

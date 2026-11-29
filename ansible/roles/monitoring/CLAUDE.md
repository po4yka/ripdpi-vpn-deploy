# role: monitoring — local-first observability

## Design decisions

Monitoring owns the root-only writable textfile ancestor as well as its shared child. Standalone sender and collector convergence use that same task before publishing metrics; recursive directory creation must not give the ancestor shared-writer permissions.

Xray log retention follows the effective service, including XHTTP-only hosts. Retirement grants only the exact diagnostic textfile to the exporter account.
Build the owner map as a complete Jinja dictionary expression. Ansible does not
expand expressions inside YAML mapping keys.

Xray rotation preserves the explicit 0640 writer/log-reader group contract:
`copytruncate` keeps the provisioned inode, owner and mode.
The capability-bounded policy service joins that group; logs have no other
reader grant. Naive logs and watchdog budgets have no group reader and stay 0600.

**Private endpoint admission precedes mutation** — `files/private_endpoint.py` normalizes a literal host:port before handler flush, packages or config writes. Loopback is allowed; a Tailnet address requires both exact `node_exporter_approved_tailnet_addresses` approval and gathered local identity. Wildcards, public/private-LAN addresses, hostnames and argument injection are rejected. `monitoring_node_exporter_endpoint` is the normalized contract shared with independent sender and verification calls.

**No external telemetry** — Prometheus node_exporter listens on 127.0.0.1
only. `scripts/probing-summary.sh` pulls metrics via SSH on demand. Nothing
egresses unless the operator runs it.

**Journald retention policy** — a drop-in sets `SystemMaxUse=1G` and
`MaxRetentionSec=14day`. Keeps logs useful without accumulating a corpus
that could be seized. No syslog forwarding. The size budget must hold the
retention: live nodes filled 500M in 7 to 9 days, so the smaller budget cut
the stated 14 days short.
A restart alone does not make the journal persistent: journald writes to
`/run` until `journalctl --flush`, and the boot-time flush leaves no marker
on an image without `/var/log/journal`. The role flushes on every run.

**Textfile producers use a shared writer group** — monitoring owns the
root-owned setgid and sticky directory, while unprivileged producers such as
honeypot join `node_exporter_textfile`. This keeps collector reads available
without granting those producers ownership or cross-producer replacement.

**Xray diagnostics exclude user identity at the source** — per-user counters
stay disabled. A hardened one-shot queries loopback StatsService every 60
seconds and exports only repository-owned technical inbound/outbound tags. It
runs as node_exporter's own account (`prometheus` by default,
`monitoring.node_exporter_user`) so its atomic textfile can remain 0600
instead of granting group or world read access.

**Xray rotation never restarts Xray** — the pinned runtime has no log-reopen signal and holds a busy log open with `O_APPEND` (it reopens by path only after an idle minute), so the policy uses `copytruncate` and runs no script. The earlier `postrotate` recovery restarted Xray on every TCP node at the same daily minute and dropped all client sessions. Lines written between the copy and the truncate can be lost; that is accepted for diagnostic logs.

**Stalled connections need a textfile exporter** — node_exporter's tcpstat, netstat and sockstat collectors give per-state counts and queue totals, not "holds data with no progress for N seconds" per listener, so `files/tcp-stall-exporter.py` reads `ss -tin` once a minute. It writes only `protocol` (listener class: p0 from `xray_port`, p1 from `nginx_xhttp_public_port`) and `state` (unacked, unsent, unread) counts; peer addresses never leave the process. A vanished client counts until the kernel gives up, so the alert needs a sustained count.

## What's done well

- **Logrotate with retention** — monitoring owns one package-wide Nginx policy
  and the Xray policy, both with daily rotation and seven retained rotations. The role
  removes the old overlapping `nginx-vpn` drop-in so every log has one owner.
- **Prometheus textfile collector enabled** — `--collector.systemd` and
  `--collector.processes` ship systemd unit states and process stats without
  any extra configuration.
- **Failure is itself observable** — collector errors atomically replace stale
  counters with `vpn_xray_stats_collection_success 0`; the failed oneshot is
  also visible through the systemd collector.
- **Disable is convergent** — removing the last Xray transport stops and removes
  the exporter timer, unit, binary, and textfile instead of exposing stale
  counters from an earlier profile.

## Pitfalls

- **Fresh-host check mode has no node_exporter unit yet** — the package task
  reports its planned change without installing the service. Check service
  state only when the package was already present; normal convergence must
  still enable and restart node_exporter.
- **node_exporter on a public port = fingerprint** — never bind anything
  other than 127.0.0.1. The role's Molecule verify asserts the loopback bind;
  `verify.yml` only scrapes the loopback address and does not prove the
  port is closed publicly.
- **Logrotate postrotate signal** — the Nginx logrotate stanza sends `USR1` to
  the nginx master so it reopens its logs; it never reloads the configuration.
  It acts only when `nginx.service` is active (a Hysteria-only node has none)
  and lets a failed signal fail the rotation instead of hiding it.
- **Nginx logrotate globs must not overlap** — never add a second policy for a
  subset of `/var/log/nginx/*.log`; logrotate rejects the complete configuration
  when the same log appears twice.
- **No alerting included** — by design. Alerting is operator-side, via
  `install-operator-crons` on a workstation, not on the server.
- **Counters reset with Xray** — graph rates or increases. They are diagnostic
  evidence, not a durable usage or billing ledger.

- Ordinary site convergence always invokes lifecycle reconciliation. The
  `monitoring_role_enabled` input selects enable or owned runtime retirement before
  secret/package guards. Disable stops units and removes only declared authority;
  shared packages, immutable runtime receipts, historical logs and recovery data
  remain available for a later explicit recovery.

Disable stops the packaged node exporter only after this role's private
ownership marker records accepted convergence. A fresh disabled role leaves an
unrelated installed exporter running; unique Xray exporter units and metrics
still retire. Shared textfile writers and log-retention policy remain intact.

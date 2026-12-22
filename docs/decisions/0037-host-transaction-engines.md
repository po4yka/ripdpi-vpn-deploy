# 0037 — One owner per host transaction, and no new transaction engines

> **Status:** Current · **Type:** decision · **Tier:** —

Status: Accepted — 2026-12-22

## Context

Several roles change live host state that can cut off all access: nginx sites, sshd, transport binaries, routes and firewall generations. Each area received its own journal and rollback code at a different time. The files are large, and each new engine adds a journal format, a lock, a recovery path and a set of crash tests.

The nginx engine was examined first. Most of its code guards an observed failure, so a rewrite as "validate, swap, reload, restore" would lose protection. Only repeated code and checks with no failure behind them were removed. Two removals are visible: the unused `--outside-site` command option (renewal uses the Python argument), and a second check of the worker generation after a retirement that changed no file. A later nginx process reads the same files, so that check protected nothing.

## Decision

### The engines and what each one owns

| Engine | Owns | State on the host |
| --- | --- | --- |
| `ansible/roles/nginx-xhttp/files/nginx_transaction.py` | Every file, link and unit of an nginx instance, the unit enablement, worker adoption, and the site transaction that holds the protected ingress open until commit | `/var/lib/vpn-nginx-publication/<unit>/` |
| `ansible/roles/runtime-release/files/runtime_release_activate.py` | The symlink from a stable binary path to one immutable downloaded release, and its return to the previous release after a failure | The release storage of the caller |
| `ansible/roles/runtime-release/files/transport_runtime_transaction.py` (`Transaction`) | A set of files, units and links that one consumer accepts or refuses as a whole | One private directory for each consumer, for example `/var/lib/ripdpi/transport-runtime`, `/var/lib/ripdpi/firewall-runtime` and `/var/lib/ripdpi/amneziawg/runtime` |
| `ansible/roles/transport-egress/files/generation.py` with `snapshot.py` | The order in which egress frontends stop, reset and start around a route generation | `/var/lib/ripdpi/transport-egress/` |
| `ansible/roles/baseline/files/sshd_transaction.py` | sshd configuration, with an automatic rollback when a new login is not confirmed, also after a reboot | `/var/lib/vpn-sshd-transaction/` |
| `ansible/roles/geodata/files/geodata_publish.py` | The `geosite.dat` and `geoip.dat` pair | `.geodata-pending` in the geodata directory |
| `ansible/roles/observability_control_plane/files/observability-authority-snapshot.py` | The fixed authority files of the observability roles | The snapshot of the running play |

Two older helpers are exceptions and are not models for new roles: `runtime_build_receipt.py` in `runtime-release` has its own journal for binaries built from source, and `naive_activate.py` in `naive` has its own lock and restart, without rollback.

The engines stay separate. Their failure models differ: sshd needs a timer that survives a reboot, nginx needs worker adoption, and a binary release needs only a link swap.

### A new role reuses an engine

A new role that changes live host state MUST use one of these engines. It MUST NOT add a journal, a lock or a rollback path of its own.

1. An nginx site, its certificate or its unit: include `nginx-xhttp` with `tasks_from: transaction` and use a new `owner` name.
2. A downloaded binary: include `runtime-release`.
3. Configuration, units and binaries that must be accepted together: write an adapter for `Transaction`, as `firewall_consumer.py` and the AmneziaWG `consumer.py` do.
4. A file that no running access path reads: use the Ansible `template` or `copy` module with `validate`. An engine is not necessary.

If no engine fits, extend the nearest one. A new engine needs a decision record that names the failure that no listed engine can cover.

### What the nginx engine keeps, and why

| Guarantee | Failure that it covers |
| --- | --- |
| The full candidate tree passes `nginx -t` in a private mount namespace before the first live write | A configuration that is valid only in part, or a bad key, breaks every site |
| The journal is durable before the first live write, and each write is an atomic replace | A deploy that is killed leaves mixed files |
| Recovery accepts only bytes, modes and receipts from the journal | Recovery overwrites a change that another tool made |
| A reload or a start succeeds only after a new, stable worker generation | `systemctl reload` returns before nginx uses the configuration |
| Compensation restores files, enablement and the runtime, in a fixed order | Dangling boot links, or a latched start limit |
| Receipts for each owner hold digests, not contents | One owner removes the files of another; secrets stay in state files |
| The site transaction holds all owners open until the egress and firewall decision | Ingress commits while egress rolls back |
| The unit lock and the certificate issuer lease | Renewal and deploy write at the same time |

The `publishing` and `activating` phases have the same recovery. Both names stay because journals on hosts and the crash tests use them.

## Consequences

- One function, `roll_back`, serves both the failed publication and the recovery after a crash. A change to the restore order applies to both. The site restore keeps its own sequence, because it also restores the receipts of all owners and can find a unit that a package installed after the capture. Check it when `roll_back` changes.
- `roll_back` does not stop a unit that systemd does not know and that does not run. Before this, a kill between the journal and the first write of a new unit made every later run fail, because `systemctl stop` refuses an unknown unit.
- Recovery removes the temporary files that a killed write left beside its targets. Before this, such a file in the self-steal release directory could hold key bytes and made every later release check refuse.
- The staged candidate, which can hold a private key, is deleted before the first live write.
- The journal and receipt formats do not change. A host with an open journal from an earlier version recovers with the new code.

## Alternatives considered

- **One common engine.** Rejected. It would put sshd, nginx and firewall recovery behind one change, and one defect could then cut off all access paths.
- **A short nginx engine without journals.** Rejected. A deploy that loses SSH in the middle is a normal event, and the crash tests show that the journal is what repairs it.

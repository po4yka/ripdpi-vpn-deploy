# 0017 — Operator scripts and Make surface decisions

> **Status:** Current · **Type:** decision · **Tier:** —

Status: Accepted — 2026-12-04

## Context

This record covers the root operator surface (`Makefile`, `pytest.ini`) and the operator scripts under `scripts/`: secrets bootstrap, blue-green replacement, state backup, address admission, reachability and reputation checks, Tailnet bootstrap, and the offline validators that `make ci-fast` runs. These decisions were recorded only as source comments. The comment ban removed those comments, so this record keeps the reasons. Decisions that [the testing reference](../reference/testing.md), [the deploy runbook](../how-to/deploy.md), [the certificates guide](../how-to/certificates.md), [the reachability matrix guide](../how-to/transport-reachability-matrix.md), the comments in `secrets/prod.secrets.example.yaml`, `scripts/DESIGN-NOTES.md` or a role `CLAUDE.md` already state are not repeated here.

## Decision

### Make surface and test configuration

#### Public-site, placement and observability input reaches scripts through the environment

The `public-site-*`, `hoster-placement-check`, `transport-activation-check` and `observability-*` targets hand operator-supplied values to their scripts as exported environment variables, and the recipes reference them only as quoted shell variables (`"$$PUBLIC_SITE_DIR"`, `"$${OBSERVABILITY_HOST_LITERAL}"`). `HOSTS`, `COHORTS` and the `OBSERVABILITY_*` inputs are captured with `$(value ...)`, so Make does not expand references inside them. The `PUBLIC_SITE_*` values reach `scripts/public_site.py` through target-specific exports. Placing a caller value in recipe text would let it inject shell or Make syntax. Validation of paths, inventory aliases, components, environments and confirmations belongs to the called script, not to Make. Other targets still expand some variables into recipe text; this record does not cover them.

Applies to: `Makefile` (`public-site-new`, `public-site-build`, `public-site-check`, `public-site-status`, `hoster-placement-check`, `transport-activation-check`, the `observability-*` targets).

#### Self-steal renewal uses one plaintext path per invocation

`renew-self-steal-cert` decrypts to a path under `RUNTIME_DIR` that carries the shell PID, and its EXIT trap runs `make clean` on that path. Two overlapping runs then never read or remove each other's plaintext.

Applies to: `Makefile` (`renew-self-steal-cert`).

#### `probe-matrix-cell` prints exactly one JSON line

`probe-matrix-cell` and `probe-matrix-control` write exactly one JSON record to stdout, including the `request-invalid` error verdict when an input is missing. `vpnd probe-matrix` parses the whole stdout of the target as one JSON value, so any extra output breaks the matrix.

Applies to: `Makefile` (`probe-matrix-cell`, `probe-matrix-control`), `vpnd/src/vpnd/commands/probe_matrix.py`.

#### Whole-repository pytest collects only authored sources

`testpaths` lists only `tests`, `scripts/tests` and `vpnd/tests`, so collection skips the mutant trees that `make vpnd-mutants` copies into `vpnd/mutants/`; collecting them would duplicate or break the suite. `pythonpath = vpnd/src` makes tests import the working-tree vpnd package, not an installed copy.

Applies to: `pytest.ini`.

### Secrets and plaintext lifetime

#### Scripts with private temporary files trap INT and TERM

A script that holds decrypted secrets or a private staging file installs `trap 'exit 130' INT` and `trap 'exit 143' TERM` next to its EXIT trap. Bash skips the EXIT trap on an untrapped signal, and fleet rotation stops `blue-green.sh` with SIGTERM. The trap runs only after the current foreground child exits, so the SIGKILL that fleet rotation sends five seconds later still skips cleanup. `backup-tf-state.sh` installs its traps before `mktemp` creates the staging file, so a signal between allocation and registration cannot leave an orphan.

Applies to: `scripts/blue-green.sh`, `scripts/bootstrap-secrets.sh`, `scripts/backup-tf-state.sh`, `Makefile` (`renew-self-steal-cert`).

#### Blue-green admits its target authority before any provider action

`blue-green.sh` requires an existing `GREEN_SOPS_FILE` that is a different file from the blue `SOPS_FILE`, a set `DEVICE_MIGRATION_PLAN`, and a 64-hex SHA-256 digest in any `DEVICE_MIGRATION_APPROVAL`. It checks these before it decrypts anything or contacts a provider, so a run that would later refuse uses no credential and mutates nothing.

Applies to: `scripts/blue-green.sh`.

#### Blue-green shreds each plaintext after its last consumer

Blue's decrypted secrets are shredded right after blue verification. Green's decrypted secrets are shredded right after verify, smoke test and migration publish, before the operator pivot prompt. No later step reads either file, and the provision, deploy and manual pivot phases can last arbitrarily long.

Applies to: `scripts/blue-green.sh`.

#### Green secrets are decrypted only after migration prepare

`blue-green.sh` decrypts `GREEN_SOPS_FILE` only after `device-migration prepare` succeeds, then runs dry-run and deploy from that plaintext. Prepare writes the migrated device credentials into the target authority. An earlier decrypt would deploy a document without them and would hold plaintext longer.

Applies to: `scripts/blue-green.sh`.

#### Hetzner key comparison runs in blue's initialized root

On Hetzner, `key_digest` evaluates both the blue and the green tfvars with `terraform console` in blue's environment and hashes only the first two fields (type and body) of each public key. Blue is already initialized and can evaluate either tfvars file before green has a workspace. The OpenSSH comment field is metadata and must not make identical keys look different.

Applies to: `scripts/blue-green.sh`.

#### The REALITY keypair comes only from the local xray binary

`bootstrap-secrets.sh` generates the REALITY x25519 keypair with the `xray` binary on `PATH` and fails when it is missing. It has no container fallback, because an unpinned container image must never generate a long-lived private key.

Applies to: `scripts/bootstrap-secrets.sh`.

#### Generated ECH keys go only into the plaintext being encrypted

The ECH configuration from `hysteria_ech.generate` is written only into the owner-only temporary plaintext that is immediately SOPS-encrypted and removed. It is not printed or written to another file, because ECH key material is secret authority.

Applies to: `scripts/bootstrap-secrets.sh`.

#### Secrets bootstrap publishes ciphertext atomically

`bootstrap-secrets.sh` encrypts into a staged file in the destination directory and renames it over the destination only after `sops` succeeds. A failed `--force` run then keeps the existing ciphertext; writing to the destination directly would truncate it before encryption could fail.

Applies to: `scripts/bootstrap-secrets.sh`.

#### A state backup is validated before encryption and durable before pruning

The pulled state passes from `state pull` through a validator to `age` in one pipe, so plaintext state never reaches disk. The validator requires state version 4, a non-negative integer `serial`, a non-empty `lineage` and a `resources` list; an empty or broken pull must never become a recovery snapshot. The ciphertext is fsynced, published by a no-clobber hard link to its timestamped name, and the staging name is then unlinked and the backup directory fsynced. A failed directory sync keeps the complete backup but exits before the success message and before pruning, because pruning older backups is safe only once the new one is durable.

Applies to: `scripts/backup-tf-state.sh`.

#### State backup retention keeps a count and an age floor

Pruning considers only backups beyond the newest 30 for each provider and environment, and removes one of those only when `find -mtime +30` reports it older than 30 full days. A count alone lets repeated runs after a bad apply push out every good backup. The glob matches the complete timestamp, so an environment prefix cannot select a sibling environment. `ls -1t` gives mtime order on Linux and macOS; `find -printf` is GNU-only.

Applies to: `scripts/backup-tf-state.sh`.

### Address admission, reachability and reputation

#### Admission rejects float-typed integers

After schema validation, `schema_version` and `port` must be Python `int`. JSON Schema accepts `443.0` as an integer, but an RFC 8785 canonical signer never emits it, so a float marks a non-canonical or forged document.

Applies to: `scripts/address_admission.py`.

#### Failures report a category, never details

Address admission converts an `OSError` or `SystemExit` from the hoster tier loader into the `TIERS_INVALID` refusal, because the loader's diagnostic names a local path that must not reach bundle-path output. The storage grant check reports any exception as `backup-storage-grant-refused` with one category (the message of the check's own `ValueError`, otherwise the exception type name) and exit 1, so output carries no provider response or credential and an unexpected failure refuses.

Applies to: `scripts/address_admission.py`, `scripts/backup-storage-grant.py`.

#### An explicit IP uses its own ASN state file

When `IP` is given, the `asn-drift.sh` state file name includes that address. An ad hoc diagnostic must not overwrite the primary host's ASN baseline.

Applies to: `scripts/asn-drift.sh`.

#### IP reputation is hosting-abuse hygiene, not burn detection

`check-ip-reputation.sh` reports listings from Spamhaus zen, an optional local FireHOL Level 1 netset and AbuseIPDB (only with `ABUSEIPDB_KEY`). These are not a filtered-path burn signal: a burn comes from AS-level behavioural scoring of traffic on filtered paths, and an address can be burned while clean here or the reverse. Burn evidence comes from filtered-vantage reachability probing (`scripts/burn-check.sh`, [the reachability matrix](../how-to/transport-reachability-matrix.md)). The FireHOL netset is read only from a local file (`FIREHOL_NETSET_FILE`, default `~/.cache/vpn-deploy/firehol_level1.netset`) that the operator refreshes out of band; the script never downloads and trusts a mutable external list. `IP` must pass both a dotted-quad pattern and `ipaddress.IPv4Address`, because later lookups reverse it into a DNS name and pass it to Python as data.

Applies to: `scripts/check-ip-reputation.sh`.

#### A Spamhaus refusal code means unmeasured, not listed

A `127.255.255.x` answer from Spamhaus zen marks that list as not measured instead of recording a listing. Spamhaus returns these codes to public and open resolvers it refuses, so the answer says nothing about the address. When no other source reports a finding, the run ends `INCOMPLETE` with exit 2 instead of reporting a clean address; the operator sets `DOH_URL` to a resolver of their own.

Applies to: `scripts/check-ip-reputation.sh`.

#### Burn-check discloses the node address to no third party by default

By default `burn-check.sh` opens one direct TCP connection from the operator workstation to the REALITY port and exits non-zero on failure, so it is safe for cron. The third-party path (`--third-party`) gives `check-host.net` the node address and makes its vantage points connect to the node; it is a manual incident tool, and `NODES` alone never enables it. The UDP/443 probe (`--udp-probe`) is also manual only, because its packet has one fixed shape. It sends a QUIC long-header packet with a reserved force-version-negotiation version, padded to 1200 bytes, and treats any reply as end-to-end delivery. A compliant QUIC server answers an unknown version before any TLS, authentication or obfuscation key is needed, so the probe needs no client credentials; 1200 bytes is the minimum datagram size a server requires before it replies. A missing reply is ambiguous (provider-edge drop or the listener ignoring the probe), so the UDP result is a warning only, and the probe is skipped when Salamander obfuscation is enabled.

Applies to: `scripts/burn-check.sh`.

#### Pending third-party results are not burn failures

Only a vantage point with a non-null result whose first entry has no address, or has an error, counts as failed. A vantage still reporting null after the poll window counts as pending, stays out of the failure count and marks the run incomplete. A slow third-party API must not page the operator with a burn verdict.

Applies to: `scripts/burn-check.sh`.

#### Hoster placement uses the bundle materializer's toggle defaults

The placement check treats `enable_xray_reality` and `enable_nginx_xhttp` as true and `enable_hysteria` and `enable_amneziawg` as false unless a profile sets them. These defaults must match the bundle materializer; otherwise the check judges a different transport set than clients receive.

Applies to: `scripts/check-hoster-placement.py`.

### Tailnet bootstrap

#### The output parent is frozen by physical path and inode

`_output_path` resolves the physical parent directory once and returns a path under it; publication reopens that parent and compares its inode. A symlink or directory swap between validation and write then cannot redirect the handoff file.

Applies to: `scripts/bootstrap-tailnet.py`.

#### Egress and payload-origin targets must be production

Tailnet bootstrap refuses an `egress` or `payload-origin` inventory section unless the environment is `prod`. These hosts have no disposable cleanup authority, so they exist only in production.

Applies to: `scripts/bootstrap-tailnet.py`.

#### The bootstrap child environment is an allowlist

The child environment starts from `deploy.execution_environment` and copies only `PATH`, `HOME`, `LANG`, `LC_ALL` and `LC_CTYPE` from the caller. Ambient provider capabilities, Git routing, Ansible plugins, tags or auth keys must not reach the source identity check, Ansible or SSH.

Applies to: `scripts/bootstrap-tailnet.py`.

#### The read-only preflight embeds the guest fragment parser

In preinstall mode the probe embeds the source of `scripts/tailnet-network-guest.py` and uses its `canonical_fragment` as the parser. The read-only preflight must not install guest code and must not keep a second validator copy that can drift from the canonical grammar.

Applies to: `scripts/bootstrap-tailnet.py`.

#### The installer process retries connection setup and merges its streams

The installer's SSH command replaces `ConnectionAttempts=1` with `ConnectionAttempts=3`, matching the SSH recovery installation; retries apply only to connection setup and never replay commands. The installer runs as `/bin/sh -c 'exec "$@" 2>&1'` with the `ansible-playbook` argv as separate arguments, so both streams land in the 1 MiB bounded capture and the fixed shell never evaluates path data.

Applies to: `scripts/bootstrap-tailnet.py`.

#### The guest's recovery stays authoritative during enrollment

The controller requires the guest's recovery foundation before the enroll RPC, so recovery is armed before any access write. When the enroll or confirm reply fails, the controller falls back to a status RPC to reconcile. After a failure with a pending capability, the controller tries status and rollback under `suppress(Exception)` and re-raises the original error; the guest's durable timer remains authoritative when this cannot observe or roll back the pending state. Handoff publication runs after that rollback block, so a publication failure cannot turn a confirmed enrollment into a logout.

Applies to: `scripts/bootstrap-tailnet.py`.

#### `accept-new` is limited to the first-boot CLI adapter

`StrictHostKeyChecking=accept-new` in the `bootstrap_readiness.py` CLI entry point serves only the first-boot wait adapter, `scripts/wait-cloud-init.sh`. Deployment supplies the canonical strict SSH prefix and does not use this path, so first-contact key acceptance does not spread to paths that rely on pinned host keys.

Applies to: `scripts/bootstrap_readiness.py`.

### Operator checks and validators

#### Audit log appends are serialized

Appends hold a lock: `flock` on a file descriptor where it exists (Linux), otherwise `lockf` with a path and command (macOS); with neither, the append fails. A cron watcher and an interactive deploy wrapper can append at the same time, and interleaved ciphertext would be dropped silently by the read path.

Applies to: `scripts/audit-log.sh`.

#### The stray plaintext scan covers every runtime directory

`audit-permissions.sh` scans `VPN_RUNTIME_DIR`, `XDG_RUNTIME_DIR`, `RUNTIME_DIR`, and the `TMPDIR` and `/tmp` runtime defaults together. A later run can use a different runtime directory from the one where an interrupted decrypt left plaintext.

Applies to: `scripts/audit-permissions.sh`.

#### Client material drops the repository public-site origin

The merged group-vars context removes `public_site_canonical_url` before client binding. The committed value is a repository-neutral placeholder that does not describe the private deployment and must not reach client material.

Applies to: `scripts/awg_client.py`, `scripts/client_payload.py`.

#### Backup configuration intake checks

The restic repository `config` file is read without a privacy requirement, because it is encrypted and may be public-readable; the repository directory and the password file must be private. After `select_target` validates the host, a second pass over the same inventory snapshot bytes extracts only `vpn-*` group membership, so host validation stays with the strict selector. Parent ownership and mode checks walk the original, unresolved path components before the path is resolved: the macOS `TMPDIR` crosses the root-owned `/var` to `/private/var` symlink, and the aliases themselves must be safe.

Applies to: `scripts/backup-configure.py`.

#### Task timing follows `profile_tasks` semantics

A task's duration runs from its start until the next task starts, so it includes any include or play overhead after it; the last task ends when stats are emitted. This matches `ansible.posix.profile_tasks`, so timings stay comparable with that callback.

Applies to: `scripts/ansible_task_timing.py`.

#### Certificate and key match compares public-key DER digests

The match check compares SHA-256 digests of the DER public keys. Unlike a modulus comparison, this works for EC keys too.

Applies to: `scripts/check-certs.sh`.

#### The commit message check skips merge commits

Commit checks read `git log --no-merges` over `base..head`. `main` accepts rebase merges only, and a rebase merge replays only the non-merge commits of the pull request.

Applies to: `scripts/check-pr-title.py`.

#### Non-secret coverage allowlist entries carry conditions

`watchdog_awg_interfaces` is allowlisted only because it holds normalized interface names without peer credentials. `_inst`, the admitted private per-loop AWG instance, is allowlisted only while templates never emit it into environment files. `hysteria_traffic_stats_secret` is generated on the host under `no_log` and must never become a SOPS key. Breaking one of these conditions makes the allowlist hide a secret from coverage.

Applies to: `scripts/check-secrets-coverage.py`.

#### Unknown Jinja filters resolve through `get()`

`_AnyName` overrides both `__contains__` and `get`, so templates that use unknown Ansible filters and tests still parse. The Jinja compiler resolves filter and test names through `get()`; overriding `__contains__` alone is not enough.

Applies to: `scripts/check-secrets-coverage.py`.

#### `hostvars` is exempt from coverage only for listed literal keys

A template that reads `hostvars` drops it from coverage only when every read has the form `hostvars[<host>]['<key>']` with a literal key in `HOSTVARS_NON_SECRET_KEYS`. `hostvars` exposes every variable of every host, secrets included, so any other access could carry a secret past the coverage check.

Applies to: `scripts/check-secrets-coverage.py`.

#### The kill-switch check walks every outbound group

Every outbound tag is evaluated, not only those reachable from `route.final`. Rules or runtime selection can pick a group that `route.final` does not reference, so a direct leak there must also be reported.

Applies to: `scripts/check-singbox-killswitch.py`.

#### Templates with task-local variables get render fixtures

Templates that Ansible renders with loop or task-local variables receive per-template values in `TEMPLATE_RENDER_VARS`, so the standalone check still renders them strictly. Role defaults cannot supply that context. Fixture values stay deterministic and non-secret.

Applies to: `scripts/check-templates-render.py`.

#### Xray semantic validation never pulls an image

When `xray` is not on `PATH`, the Docker fallback runs only if the image is already cached locally; otherwise the check fails with validation unavailable, so the lint step makes no implicit network pull and does not pass without validation. The fallback mounts the render log directory at the same path inside the container, because `xray run -test` opens the log files named in the rendered config, and it passes `run -test` directly because the image entrypoint is the xray binary. A failure reports only the last four output lines, because startup banners and log-routing noise come before the real error.

Applies to: `scripts/check-templates-render.py`.

## Consequences

A change to this code must keep these properties:

- The targets named above never place caller values in recipe shell text, and scripts stay the owner of input validation.
- Every decrypted or private staging file has an owner that removes it on EXIT, INT and TERM, and plaintext exists only between its producer and its last consumer.
- Ciphertext and backups are replaced only after the new copy is complete and, for state backups, validated and durable; retention never removes the last good state backups.
- Refusals report categories; no path, provider response or secret reaches output.
- Admission, burn and reputation results keep their meaning: abuse listings are not burn evidence, pending results are not failures, a refused lookup is not a clean result, and a non-canonical attestation refuses.
- Tailnet bootstrap keeps its inode-frozen output, allowlisted child environment, single canonical fragment grammar and guest-side recovery authority.
- The offline validators keep their coverage scope, including the `hostvars` key list, and make no network fetch.

If these are ignored, the failures are silent: plaintext outlives its use, a bad apply erases recovery snapshots, a forged attestation or a slow API produces a wrong verdict, a symlink swap redirects a handoff file, or a coverage allowlist hides a secret.

## Alternatives considered

- A container fallback for REALITY key generation: rejected, because an unpinned image must not generate a long-lived private key.
- Count-only state backup retention: rejected, because repeated runs after a bad apply can push out every good backup.
- `find -printf` for backup ordering: rejected, because it is GNU-only.
- Comparing the RSA modulus for certificate and key match: rejected, because it does not work for EC keys.
- Downloading the FireHOL netset at runtime: rejected, because the script must not fetch and trust a mutable external list.
- A second copy of the Tailnet fragment validator in the preflight: rejected, because it can drift from the canonical grammar.

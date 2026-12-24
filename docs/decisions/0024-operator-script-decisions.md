# 0024 — Operator script decisions

> **Status:** Current · **Type:** decision · **Tier:** —

Status: Accepted — 2026-12-04

## Context

The `scripts/` tree holds the operator entry points and their Python helpers: the task lifecycle tool (`scripts/tasks/taskctl.py`), the template render environment used by snapshot and role-render tests, the OpenTofu wrapper and its backend, state and plan-policy helpers, local test harnesses, and the recipient destination boundary (destination policy, egress configuration, kernel policy and the SOCKS normalizer). The decisions below were previously recorded only as source comments. The comment ban removed those comments. This record keeps the decisions that no other document holds. Decisions that reference pages or a remaining script header already state stay there, for example: [the recipient destination boundary](../reference/transport-egress.md) and [the AmneziaWG cohort reference](../reference/awg-cohorts.md).

## Decision

### Task lifecycle

#### Owners of purged sources keep their mapping rows

Every active owner task that keeps a historical relation to a purged source task must also keep the matching shared-evidence mapping rows. A purged source record is immutable. Without this rule an owner could remove the requirement-level contract after the source left the working tree.

Applies to: `scripts/tasks/taskctl.py`

#### Export binds its inputs to HEAD

After a clean `git status --ignored=matching --untracked-files=all` check, export lists every input with `git ls-tree HEAD` and compares the SHA-1 blob ID of each working-tree file with the committed blob ID. `git status` does not show assume-unchanged or skip-worktree edits, and it compares against an index that can change; the blob comparison binds the exported bytes to the commit itself.

Applies to: `scripts/tasks/taskctl.py`

#### History scans cache by content

Task record blob text is cached by blob ID and read once. Revisions with the same task-record tree ID or an identical tree listing share one snapshot object. Most revisions leave most task records unchanged, so history scans would otherwise read and parse identical data again. Snapshot sharing is safe only because snapshots are read-only. Blobs read through `git cat-file --batch` are decoded with `io.TextIOWrapper` defaults (locale codec, universal newlines), because their text must equal the text that `run_command` text mode gives; otherwise a cached read and an uncached read could differ.

Applies to: `scripts/tasks/taskctl.py`

#### Pinned tools are admitted before the history scan

When upstream checks are enabled, `validate_repository` admits the pinned `mdtask` binary, and the pinned `openspec` binary when any task requires a specification, before it loads state and scans terminal history. The history scan is slow. A missing pinned tool must refuse first.

Applies to: `scripts/tasks/taskctl.py`

#### Evidence-transfer checks cover only changed records

The unmapped evidence-transfer check runs only for specification-backed tasks whose verification record is changed in the working tree, untracked, or changed inside the `--base` range. Validation without `--base` does not scan commit history. Only base-aware validation scans the reviewed range, so a previously committed unmapped transfer is reported only when a base is given. The full transfer scan is slow, and only changed records can introduce a new transfer.

Applies to: `scripts/tasks/taskctl.py`, `scripts/tests/test_taskctl.py`

#### The steps lock lives in the Git common directory

The lock for `steps add`, `steps done` and `steps set` is `taskctl-steps.lock` in the Git common directory, and taskctl never unlinks it. Callers in linked worktrees must share one lock. If the file were unlinked, a waiting process could lock the old inode while a new process creates and locks a new one.

Applies to: `scripts/tasks/taskctl.py`

#### Dropped execution IDs stay reserved

Before it allocates a new step ID, `steps add` adds the step IDs recorded in the drop receipts of dropped tasks to the used set. IDs must stay unique even when a dropped task came from another clone. A reused ID would make historical receipts ambiguous.

Applies to: `scripts/tasks/taskctl.py`

### Template render environment

#### Render inputs emulate expression-valued role defaults

The render inputs set `xray_etc_dir` from `xray_config_dir` and compute `xray_access_log_enabled` from `vpn.enable_policy_ratelimit`. The role defaults for these variables are expressions over other variables, not exact variable references, so the exact-reference resolver cannot supply them. Templates that consume the effective configuration directory then render the same path as the role.

Applies to: `scripts/template_render.py`

#### Synthetic render inputs are render-only

Observability snapshots use synthetic private endpoints and a staging environment. Transport egress rendering uses concrete synthetic identities, UIDs and documentation addresses. These values make snapshots concrete without admitting a real host or changing the inert deployment defaults. They are never evidence of host readiness.

Applies to: `scripts/template_render.py`

#### Template checks render with `trim_blocks`

The repository render environment enables `trim_blocks`. The Ansible template module and template lookup render with `trim_blocks`; without it, snapshots differ from deployed output.

Applies to: `scripts/template_render.py`

#### Jinja's `default` filter wins over Ansible's

Ansible core filters are registered with `setdefault`, so Jinja's built-in `default` filter stays in place. Jinja's filter works with `StrictUndefined`. Ansible's filter expects its own `Undefined` implementation.

Applies to: `scripts/template_render.py`

#### `to_json` is HTML-safe only in autoescaped templates

The render environment replaces `to_json` with a filter that emits `htmlsafe_json_dumps` when autoescape is on (HTML and XML templates) and ordinary `json.dumps` otherwise. JSON inside an HTML script must stay valid without script-closing characters, while configuration artifacts must keep ordinary JSON serialization instead of HTML escapes.

Applies to: `scripts/template_render.py`

### OpenTofu wrapper, backend and state

#### The wrapper runs with umask 077

`scripts/terraform-env.sh` sets `umask 077` before any `tofu` call. State, its backups and saved plans can contain provider-generated credentials.

Applies to: `scripts/terraform-env.sh`

#### Scheduled state reads are limited to fixed public outputs

When cron supplies `MONITOR_STATE_IDENTITY_SOPS_FILE`, the wrapper accepts only `output -raw server_ipv4`, `output -raw service_ipv4` and `output -raw admin_user`. It decrypts the identity and the state passphrase through nested `sops exec-env` and unsets the identity variable before `exec`. Cron supplies encrypted documents only for these public output reads. The monitor, its probes and its notification clients must never inherit state credentials.

Applies to: `scripts/terraform-env.sh`

#### S3 backend init always forces `use_lockfile`

Outside the CI local backend override (`ci_backend_override.tf`), `init` always passes `-backend-config=use_lockfile=true` after the backend file. The S3 backend must lock even if a backend file holds an HCL override that disables locking.

Applies to: `scripts/terraform-env.sh`

#### The backend parser accepts only literal HCL

The ops backend files hold only literal HCL assignments, and the parser refuses expressions. The restore client then cannot resolve a backend object differently from OpenTofu.

Applies to: `scripts/tofu_backend.py`

#### The credential refusal survives a parse error

When backend parsing fails, a pattern search for credential assignments still runs. A match raises `credential in backend file` instead of the generic parse error. An unquoted credential makes the HCL invalid, and the operator must still get the clear credential refusal.

Applies to: `scripts/tofu_backend.py`

#### The lock probe backend skips the per-provider key check

With no provider (`--check-probe-backend`), the parser skips the `key = "state/<provider>/terraform.tfstate"` check. The `use_lockfile` and `workspace_key_prefix` checks still apply. The disposable lock probe supplies its own run-specific key at init.

Applies to: `scripts/tofu_backend.py`, `scripts/state-lock-probe.sh`

#### The backend snapshot equals the hashed settings bytes

The snapshot file is written from the exact settings bytes whose SHA-256 names the `.terraform-env/<workspace>/<digest>` data directory. OpenTofu init data must be bound to the same backend bytes that selected its directory.

Applies to: `scripts/tofu_backend.py`

#### A state pull timeout kills the whole process group

On timeout or oversize, the state pull kills the whole session with `os.killpg(SIGKILL)` and ignores `ProcessLookupError` and `PermissionError`. The wrapper's `tofu` child keeps the stdout pipe open, so killing only the wrapper does not end the read. macOS reports `EPERM` for a group whose members are already zombies.

Applies to: `scripts/tofu_state.py`

### Plan policy

#### The plan policy accepts plan bytes on stdin

`evaluate` accepts the plan as bytes and passes it to Conftest on stdin (`--parser json -`). Recovery reads an encrypted saved plan, and its decrypted view must stay in pipes and never touch disk.

Applies to: `scripts/terraform-plan-policy.py`, `scripts/recovery_runtime.py`, `scripts/check-bootstrap-guard-plan.py`

#### The Green SSH identity must be passphrase-free

The Green plan check reads the selected SSH identity with `ssh-keygen -y -P ''` and a closed stdin. Deployment uses `BatchMode` with `IdentityAgent=none`, so it can never prompt for a passphrase.

Applies to: `scripts/terraform-plan-policy.py`

#### The Green plan check prints only a categorical failure

Parser and subprocess errors in the Green plan check print one fixed message. Those errors can contain plan data or the private key path.

Applies to: `scripts/terraform-plan-policy.py`

### Local test harnesses

#### The AWG source-candidate test runs only against a local Docker daemon

The runner inspects the active Docker context and refuses unless its endpoint is a `unix://` socket and `DOCKER_HOST`, when set, names the same endpoint. A Docker context can point at a remote daemon, and this test starts privileged containers with the host cgroup namespace.

Applies to: `scripts/test-awg-source-candidate.py`

#### The container name is owned before `docker run`

The runner generates the container name `ripdpi-awg-source-<uuid4>` before `docker run` and treats startup as uncertain until the daemon returns a container ID. After an uncertain startup, cleanup polls for the owned name until one deadline, removes it once it appears, and otherwise raises that cleanup is unconfirmed; one absent `inspect` is never proof of cleanup. A timed-out create request may still be in flight at the daemon, and the owned name is the only handle for bounded cleanup.

Applies to: `scripts/test-awg-source-candidate.py`

#### Concurrent source-bundle cache publication is idempotent

The AWG source-candidate runner accepts `FileExistsError` when it hard-links a staged bundle into the cache, because another owned invocation has already published that immutable entry. It then checks the cached file for regular type, ownership, link count and mode before use. Cache entries are immutable and keyed per pair and component, so a concurrent publisher writes the same content; the check after the link still refuses unsafe ownership.

Applies to: `scripts/test-awg-source-candidate.py`

#### Wait for the systemd bus before `systemctl --wait`

After it starts the systemd container, the runner first runs the `WAIT_SYSTEMD` helper, which waits for `/run/systemd/private` to accept connections (45-second limit), and only then calls `systemctl is-system-running --wait`. `systemctl --wait` handles boot states only after the systemd bus listens; an earlier call fails without a real cause.

Applies to: `scripts/test-awg-source-candidate.py`

#### Client probes use a portable timeout wrapper

`run_timeout` uses `timeout` when present, then `gtimeout`, and otherwise runs the command without a limit. macOS has no `timeout`; coreutils installs it as `gtimeout`. These probes run on operator workstations and client hosts. On Linux the wrapper resolves to `timeout`, so Linux behaviour does not change.

Applies to: `scripts/test-tls-policing.sh`

#### The TLS policing ramp cools down between bursts

The probe walks its steps in sequence and sleeps for the cooldown (default 120 seconds) between bursts. A triggered policing block lasts 60 to 120 seconds on the client-target pair. Without the cooldown, the block from one burst contaminates the next measurement.

Applies to: `scripts/test-tls-policing.sh`

#### Mutation runs isolate the user environment

The mutation environment starts from `env -i`. `HOME`, the `XDG_*` directories and `TMPDIR` move into the scratch tree, and `GIT_CONFIG_GLOBAL=/dev/null` and `GIT_CONFIG_NOSYSTEM=1` disable Git configuration. Only `PATH` and an already acquired `BUILD_GATE_HELD` pass through from the caller; the rest are fixed values: the C locale, `PYTHONUTF8=1`, `PYTHONNOUSERSITE=1`, the scratch `PYTHONPATH` and build job limits of 2. A mutated guard can fall through to operator configuration or credentials; only public tool paths and the acquired gate may enter the run.

Applies to: `scripts/test-vpnd-mutants.sh`

#### The mutation verdict needs the exported statistics and the survivor list

After `mutmut run`, the wrapper calls `mutmut export-cicd-stats` to write `mutmut-cicd-stats.json`, which `scripts/check-vpnd-mutation-results.py` reads. The pinned mutmut 3.8 does not write that inventory during `run`. The wrapper also writes `mutmut results` to `mutmut-results.txt` and fails if it cannot list them, because a verdict without the survivor list is not actionable.

Applies to: `scripts/test-vpnd-mutants.sh`

### Destination policy

#### NAT64 and 6to4 prefixes are denied

`IPV6_DENY` includes `64:ff9b::/96` and `2002::/16` in addition to the unspecified, loopback, unique local, link-local and multicast ranges. NAT64 and 6to4 addresses embed an IPv4 address, so they can reach the denied private IPv4 ranges.

Applies to: `scripts/transport_destination_policy.py`

#### Deny feed size is bounded before the split

Before `splitlines`, `_deny_lines` counts both line feeds and carriage returns against `2 * limit + MAX_DENY_COMMENT_LINES` and refuses a feed above that bound. Comment lines do not count as entries, so the entry limit alone would let a feed of comments force an unbounded `splitlines` allocation; the bound gives comments a fixed headroom of 4096 lines instead. A CRLF file counts each line twice, so the entry limit is doubled.

Applies to: `scripts/transport_destination_policy.py`

#### Deny feed names use a regex, not `canonical_name`

Deny feed lines are lowercased and validated as A-labels with one compiled byte regex. They do not go through `canonical_name`. Feed lines are already A-labels, and a full `canonical_name` call per line costs seconds on the smallest node class at the 500,000-name limit.

Applies to: `scripts/transport_destination_policy.py`

#### Names are lowercased before the IDNA codec

`canonical_name` lowercases names with `str.lower()` before IDNA encoding. Case normalization first means that patch-level Unicode changes in the codec cannot give uppercase deviation characters a different admission policy; Python 3.12.15 changed the codec behaviour for uppercase sharp-s. The policy never casefolds.

Applies to: `scripts/transport_destination_policy.py`

#### IPv4-mapped IPv6 deny ranges are refused

A deny range whose network address is IPv4-mapped IPv6 is invalid deny data. Lookups normalize mapped addresses to IPv4, so such a range could never match and would give false assurance.

Applies to: `scripts/transport_destination_policy.py`

#### A resolution failure during admission does not refuse

If `getaddrinfo` fails while deny data is admitted, the check returns without a refusal. Only a resolved answer set in which every address is denied refuses. An unresolved name cannot show a range match, and runtime admission in the normalizer still decides each connection.

Applies to: `scripts/transport_destination_policy.py`

### Egress runtime

#### The resolver timeout keeps a two-second budget

`timeout_seconds` is 1 with two upstream resolvers and 2 with the single local forwarder; `attempts` is 1. The single forwarder keeps the two-second total budget that the two upstreams had, and its first answer includes a DNS-over-HTTPS handshake.

Applies to: `scripts/transport_egress_config.py`

#### Management listeners are found by owning process

In addition to the ports that `sshd -T` reports, recovery and control listeners are found in `ss -H -l -n -p -t -u` output by owning process (`sshd`, `sshd-session`, `vpnd`), not by assumed port numbers. Guessed ports would miss relocated or recovery listeners and leave management ports outside the destination policy.

Applies to: `scripts/transport_egress_host_context.py`

#### A namespace input chain guards the plaintext gateway

In the WARP namespace, an input chain at priority -5 drops TCP to the gateway port from every source other than the host side of the namespace link, and from every interface other than `rpd-warp-ns`. It accepts UDP to the gateway address only from the host side through `rpd-warp-ns` with a source port in the reserved pool, and drops all other UDP to that address. Remote processes and namespace-root processes must not reach the plaintext gateway.

Applies to: `scripts/transport_egress_kernel.py`

#### Interface matchers are canonicalized before hashing

Before the kernel ruleset is hashed, `meta iif` and `meta oif` matchers are rewritten to the interface's numeric index. nft JSON shows a numeric matcher as the current interface name, but as a numeric string after the interface is deleted. Without this step the same wire matcher hashes differently and breaks the owned-authority comparison.

Applies to: `scripts/transport_egress_kernel.py`

#### Every regular chain reachable from postrouting is audited

The audit walks every regular chain that a postrouting base chain can reach and refuses destination mutations in it. A regular chain inherits every hook that can reach it, so the output checks cannot constrain destination mutations reached from postrouting.

Applies to: `scripts/transport_egress_kernel.py`

#### Unparseable socket addresses still go through port ownership

When `normalize_address` refuses an `ss` endpoint address, the socket check keeps the raw text and still runs the port-range ownership check. `ss` can report wildcard endpoints that are not literal addresses.

Applies to: `scripts/transport_egress_kernel.py`

#### Kernel publication and its receipt roll back together

If any step fails after `nft -f` publication, the kernel helper restores the previous ruleset and rewrites the old private receipt; with no previous receipt it deletes the new table. Kernel publication and its private receipt form one compensating transaction. Consumers stay stopped until the caller confirms the accepted generation.

Applies to: `scripts/transport_egress_kernel.py`

#### Kernel helper refusals print fixed codes only

A `BoundaryError` prints its fixed literal code after `transport-egress-boundary-refused:`; any other error prints only its exception type name. Codes are literals, never addresses or paths, so operators can act on them without the diagnostic leaking recipient data.

Applies to: `scripts/transport_egress_kernel.py`

#### The SOCKS frame reader never reads past the frame

`_frame` reads one byte at a time and stops when the requested handshake frame is complete. If the reader consumed application data after the frame, payload bytes after the handshake would be lost or misrouted.

Applies to: `scripts/transport_egress_normalizer.py`

#### UDP relay sockets request a 256 KiB receive buffer

Each UDP relay socket requests a receive buffer of 256 KiB (Linux accounts for two times this value). The earlier value of 16 KiB held about 14 full datagrams, and the relay loop moves one datagram for each turn, so an ordinary QUIC burst lost packets. Reason for the limit: 128 associations have two sockets each, and the unit sets no memory limit. For active associations the worst case is 128 MiB, when every buffer is full, and 1 MiB for each socket would make it 512 MiB. The send buffer stays at 16 KiB, because a datagram on the loopback path leaves the sender's account when the kernel delivers it.

Applies to: `scripts/transport_egress_normalizer.py`

#### Control channel activity ends a UDP association

When the client or backend control TCP connection becomes readable, the UDP association ends. No control data is part of an established UDP association, so readability means close or protocol abuse.

Applies to: `scripts/transport_egress_normalizer.py`

### Transport semantics

#### The source-pair header check skips malformed values

When an AWG profile does not use the reviewed source pair, `source_errors` checks each header against the earlier peers' singleton type mapping and skips a value that does not parse as a range. `profile_errors` already reports malformed header values, so a second report here would duplicate the error.

Applies to: `scripts/transport_semantics.py`

#### The published XHTTP path is refused

A served frontend must never use the XHTTP path `/app-sync`. Repository examples published this path, so it is a public fingerprint.

Applies to: `scripts/transport_semantics.py`

## Consequences

A change to these scripts must keep each rule above or replace this record with a new one. The main failure modes if a rule is ignored are:

- Task lifecycle: an owner can drop a purged source's mapping contract, an export can ship uncommitted bytes, two worktrees can write steps at the same time, and a dropped step ID can be reused. Cache changes that mutate shared snapshots or decode blobs differently make history validation depend on cache state.
- Template render: snapshots stop matching deployed output when the render environment drops `trim_blocks`, replaces Jinja's `default` filter, stops emulating expression-valued defaults or applies one `to_json` serialization to both HTML and configuration templates. Synthetic inputs must never be read as host evidence.
- OpenTofu: a wider umask exposes state, backups and plans. A scheduled job that reads more than the fixed outputs can leak state credentials to monitors. A backend without forced locking, with expressions, or with a snapshot that differs from the hashed bytes lets state access diverge from OpenTofu. A state pull that kills only the wrapper can hang.
- Plan policy: a plan written to disk or echoed in a diagnostic leaks plan data; a passphrase-protected Green identity stalls deployment.
- Test harnesses: remove the cooldown, the bus wait or the environment isolation and the results become false or the run reads operator configuration. Without the local-daemon check a privileged container can start on a remote host; without the owned name a timed-out startup can leave an untracked container.
- Destination policy and egress runtime: removing a denied prefix, a size bound, an interface canonicalization, a chain audit or a namespace guard reopens a path to private destinations or to the plaintext gateway, or breaks owned-authority comparison. A frame reader that reads ahead corrupts relayed payload. A kernel diagnostic that prints exception text can leak recipient addresses.

## Alternatives considered

- Validate deny feed names with `canonical_name` per line: refused because it costs seconds on the smallest node class.
- Casefold names before the IDNA codec: refused because casefolding erases the sharp-s identity before the round-trip check.
- Locate management listeners by assumed port numbers: refused because relocated or recovery listeners would be missed.
- Rely on `git status` alone for export: refused because it hides assume-unchanged and skip-worktree edits and compares against a mutable index.
- Treat one absent `docker container inspect` after a timed-out startup as cleanup: refused because the create request may still be in flight.

The comments recorded no other alternatives.

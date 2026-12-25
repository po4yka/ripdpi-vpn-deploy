# 0020 — Operator script safety decisions

> **Status:** Current · **Type:** decision · **Tier:** —

Status: Accepted — 2026-12-04

## Context

The `scripts/` tree holds operator entry points that touch secrets, hosts and the operator workstation: fleet rotation, the operator cron installer, bootstrap and subscription issuance, SSH recovery installation, liveness sentinel installation, the vpnd and AWG client tool installers, the network exposure gate and the observability operator. The decisions below were previously recorded only as source comments. The comment ban removed those comments. This record keeps the decisions that no other document holds. Decisions that other pages already state stay in those pages: [the protocol liveness reference](../reference/protocol-liveness.md), [the subscription plane reference](../reference/subscription-plane.md), and decision records 0017 (operator scripts and Make surface), 0019 (device lifecycle and fleet scripts) and 0025 (operator scripts).

## Decision

### Fleet rotation

#### Dry-run does not load migration inputs

`execute_rotation` imports `device_migration_io` and reads the device migration plan only inside a real rotation. A dry-run must stay independent of every migration and credential input that the fleet plan names.

Applies to: `scripts/fleet_rotation.py` (`execute_rotation`)

#### Each rotation runs `blue-green.sh` as a child

`execute_rotation` starts `scripts/blue-green.sh` in its own process group for each rotation instead of reimplementing its steps. That script keeps every interactive provider, deploy and pivot gate, and a second implementation could skip one.

Applies to: `scripts/fleet_rotation.py` (`execute_rotation`)

#### The confirmation prompt reads stdin one byte at a time

`operator_confirm` reads the answer with `os.read` one byte at a time until the first newline, and refuses an answer longer than 32 bytes. `scripts/blue-green.sh` inherits the same stdin. A buffered read would consume answers that belong to the later blue-green prompts.

Applies to: `scripts/fleet_rotation.py` (`operator_confirm`)

### Input validation

#### ASN entries reject booleans

The avoid-list loader checks each `asn` with `type(...) is int`. JSON `true` decodes to a Python `bool`, and `isinstance(..., int)` accepts a `bool`.

Applies to: `scripts/hoster-avoid-asns.py`

#### A full advisory page refuses

The release check requests the security advisories with `per_page=100`. When the response holds 100 or more entries, the check raises `advisory-page-incomplete`. A full page cannot prove that the list is complete, so the check fails closed instead of paginating.

Applies to: `scripts/hysteria_release.py`

#### Year 0000 maps to the oldest time

A timestamp that starts with `0000-` parses to `datetime.min` in UTC. RFC 3339 admits year zero. That year is older than every value the gate compares, but it is outside the range that `datetime` supports.

Applies to: `scripts/network-exposure-gate.py`

#### Default-route prefixes are refused

The exposure policy refuses any prefix of length 0 as `default-route-prefix`. Drop rules render before the management accept rules, so a default route would cut the deploy SSH session.

Applies to: `scripts/network-exposure-gate.py`

### Secret-bearing output

#### Diagnostics are categorical

Error text from parsers and tools never reaches operator output, because it can echo input or credential material:

- The subscription issuer prints a `ValueError` message only when it is in a fixed allow-list; any other message prints `private transaction refused`.
- The Naive client raises only `encrypted document operation failed` when SOPS fails and discards the captured stderr.
- The observability operator replaces any local template render exception with `local template render rejected`, chained from `None`. Jinja and YAML messages can include supplied secret values.
- The liveness sentinel installer maps only the emitter's two exact refusal lines (`client-payload: payload-input-unavailable` and `client-payload: payload-deadline-exceeded`) to categories. Any other emitter failure reports `command-failed`, because other emitter output can contain payload content.

Applies to: `scripts/issue_sub_token.py` (`main`), `scripts/opslib/naive_client.py`, `scripts/observability-operator.py` (local render), `scripts/install_liveness_sentinel.py` (`EMITTER_REFUSALS`)

#### Private material never enters argv

The subscription QR is rendered to a private `mkstemp` file, and `qrencode` receives the URL on stdin. The URL is a bearer credential, and other local users can read process argument lists. The exposure gate writes the public key, the signature and the signed document to `0600` files in a private temporary directory and passes only their paths to `openssl`. The OpenSSL verify interface needs files, and neither policy content nor signatures may appear in argv or logs.

Applies to: `scripts/issue_sub_token.py` (QR rendering), `scripts/network-exposure-gate.py` (signature verification)

#### ECH generation returns only public identity

The operator-facing result of an ECH generation holds only the ECH `generation` and the profile name. The ECH key material stays inside the SOPS document.

Applies to: `scripts/hysteria_ech.py`

#### The subscription audit note is categorical

The audit note records only the format, the refresh flag and the names of the overridden fields. The payload, the delivery authority and the keyed digest are private and stay out of the audit log.

Applies to: `scripts/issue_sub_token.py` (audit append)

#### Recipient-facing link names are neutral labels

Each link fragment is replaced with a neutral display name: a primary label for the first link and a numbered backup label for each other link, with a transport suffix for Hysteria2 and AmneziaWG. Recipients see these names, and the outbound tags name the infrastructure.

Applies to: `scripts/incy_config.py`

### Operator crons

#### Notification and resolver destinations have no default

`NTFY_URL` (scheduled alert notifications) and `DOH_URL` (the resolver for the reputation and ASN checks) default to empty. Neither service has a public default; the operator supplies their own. `ntfy-curl-config.sh` requires `NTFY_URL` and a topic and prints a curl configuration with the destination and the optional token. The topic and the token come from `NTFY_TOPIC` and `NTFY_TOKEN`, or from `watchdog_secrets` in `VPN_SECRETS_FILE` or `SOPS_FILE` when `NTFY_TOPIC` is empty. The lookup does not print the values: it starts the script again with them in its environment, so a manual run cannot show them in a terminal. Callers pipe the output to `curl --config -`, so the topic and the token stay out of every process argument list.

The installer writes the paths `SOPS_FILE` and `SOPS_AGE_KEY_FILE` on the lines of the jobs that send alerts, and never the topic: whoever knows the topic can read or send its alerts, and a crontab is readable in backups. An alerting script tries to send when `NTFY_URL` or `NTFY_TOPIC` is set, so a missing topic is an error in the log and not a silent skip. The installer only warns when it cannot read the topic, because `.fleet.mk` can also export it.

Applies to: `scripts/install-operator-crons.sh`, `scripts/ntfy-curl-config.sh`, `scripts/opslib/ntfy_credentials.py`

#### The warm-spare watcher sends one alert for each state

The watcher runs every two minutes. It sends an alert when the state changes, when a new OTP replaces an expired one, and again after 24 hours, and it sends one message on recovery. `last-notice` in the private state directory holds the last delivered key and time. A failed push is not recorded, so the next run sends it again. Without a notification service the watcher prints the text on each run.

Applies to: `scripts/warm-spare-watcher.sh`

#### Values embedded in cron lines are restricted

`PROVIDER`, `ENV` and `WARM_SPARE_ENV` must match `[A-Za-z0-9._-]+`, and `PAYLOAD_THROTTLE_HOST` must match `[A-Za-z0-9._:-]+`. The state backup files (`STATE_IDENTITY_SOPS_FILE`, `STATE_PASSPHRASE_SOPS_FILE`) and the self-steal files (`SELF_STEAL_SOPS_FILE`, `SELF_STEAL_DNS_ENV_FILE`) must be absolute paths without `%`. cron cuts a line at `%` and turns it into a newline, the job line runs in a shell, and cron runs each job from the repository directory.

Applies to: `scripts/install-operator-crons.sh`

#### Job secrets exist only in `sops exec-env` children

The state backup runs inside `sops exec-env` for the identity file, which wraps `sops exec-env` for the passphrase file. The self-steal renewal command is `%q`-quoted as one argument to `sops exec-env` over the DNS environment file, because the command string is parsed twice (by the cron shell and by `exec-env`). The state key pair, the passphrase and the DNS API key never appear in the crontab or in the parent environment.

Applies to: `scripts/install-operator-crons.sh` (state backup and self-steal renewal jobs)

#### Operator tool directories precede system paths

The cron `PATH` lists the directories of the resolved `python3`, `sops`, `age` and the other operator tools before `/usr/local/bin`, `/usr/bin` and `/bin`, unless `OPERATOR_PATH` is set. The validated operator Python must come before the dependency-minimal macOS `/usr/bin/python3`.

Applies to: `scripts/install-operator-crons.sh` (`build_operator_path`)

#### The payload-throttle log lives in an owner-only state directory

The payload-throttle job logs to `vpn-provision/logs` under the XDG state directory instead of a predictable name in world-writable `/tmp`. `ensure_log_dir` creates that directory only on the real install path, so `--dry-run` never changes the filesystem. It applies `chmod 0700` only to the leaf directory, so a custom `XDG_STATE_HOME` keeps the permissions that its owner chose.

Applies to: `scripts/install-operator-crons.sh` (`payload_throttle_log_dir`, `ensure_log_dir`)

#### Managed features are parsed from Make goals

The installer derives the managed features from the Make goal of each entry after it removes backslashes. Both the previous and the current installer layouts run one Make goal per entry, and nested `sops` commands escape spaces with backslashes.

Applies to: `scripts/install-operator-crons.sh` (`managed_features`)

#### The crontab is read whole before any write

`crontab -l` output is captured to a file before any writer starts. A non-zero exit counts as an empty table only with status 1, empty stdout and the exact `no crontab for <user>` diagnostic, with or without a `crontab: ` prefix. A failed read can return partial stdout, and Vixie cron, Cronie and macOS all report an absent table on stderr.

Applies to: `scripts/install-operator-crons.sh`

### Bootstrap and subscription issuance

#### `SUBSCRIPTION_DIR` syntax is restricted

`SUBSCRIPTION_DIR` must be absolute, use only `[A-Za-z0-9_./-]` and contain no `..`. The path is interpolated into remote root commands over SSH, so shell syntax must be refused.

Applies to: `scripts/issue-bootstrap.sh`

#### Terraform identity outputs have no fallback

`admin_user` and `server_hostname` come from Terraform outputs, and the script fails when they are missing. A guessed user or a bare address would publish to, or name, the wrong endpoint.

Applies to: `scripts/issue-bootstrap.sh`

#### Direct issuance refuses mirror mode and separates SSH failure

Before it installs a payload, the script checks that `.vpn-sub-mirror-generations` and `.vpn-sub-mirror-current` are absent and refuses otherwise. Mirrored generations do not consume direct writes, so a direct bearer payload would be silently ignored. Exit status 255 from that check is ssh's own failure and reports a refused pinned connection, not mirror mode. An unknown or changed host key ends issuance there, before any payload leaves the controller.

Applies to: `scripts/issue-bootstrap.sh`

#### The expiry metadata is installed before the payload

The `.meta` file with the expiry epoch is installed before the payload file. An interrupted issuance must not create an unbounded grant. When the metadata is lost, the token's own timestamp stays authoritative.

Applies to: `scripts/issue-bootstrap.sh`

#### Missing `qrencode` downgrades `--qr`

When `qrencode` is absent, the script warns and clears the QR request instead of exiting. The token is already installed on the host, and an exit would skip the audit-log entry for a live grant.

Applies to: `scripts/issue-bootstrap.sh`

#### Legacy registry records are redelivered, not compared

On `--refresh-token-stdin`, the issuer reuses the stored `delivery_options`, or options rebuilt from the legacy fields, to deliver the payload again. Old records have no `last_payload_identity` to compare. They can be delivered again on request, but `client-drift.py` reports them as `unknown` and never as current.

Applies to: `scripts/issue_sub_token.py`, `scripts/client-drift.py`

### SSH recovery installation

#### `-o` path values are quoted for OpenSSH

`IdentityFile=` and `UserKnownHostsFile=` values are wrapped in double quotes, with backslash and quote escaping, before `shlex.join`. These values go through OpenSSH configuration quoting in addition to the outer shell quoting that Ansible removes with `shlex.split`. Both layers must be escaped.

Applies to: `scripts/install-sshd-recovery.py` (`portable_ssh_arguments`)

#### Connection setup is tried three times

`ConnectionAttempts=1` becomes `ConnectionAttempts=3`. Only transport setup is retried, and every attempt uses the same pinned identity. A disposable node can drop a TCP SYN while Ansible opens its SSH session.

Applies to: `scripts/install-sshd-recovery.py` (`build_invocation`)

#### Closing the master is best effort

`close_master` catches `OSError` and `SubprocessError` and returns without raising. It runs in a `finally` path while another error can already be in flight, and a raise would hide that error. `ssh -O exit` runs with the environment, and so the `PATH`, given to Ansible: the same `ssh` binary computes the same `%C` control socket name. A close failure is ignored because `ControlPersist=60` still ends the master and the run removes its private socket directory.

Applies to: `scripts/install-sshd-recovery.py` (`close_master`)

#### Ansible output, inventory and sockets stay private

`main()` captures and discards both Ansible output streams, because `no_log` alone does not protect values from Ansible's own debug internals; an uncertain installation stays in the install journal. It writes a one-node inventory in its own temporary directory, so Ansible cannot discover unvalidated `host_vars` or `group_vars` beside the operator inventory. The control sockets go in a short `0700` directory under `/tmp` with the prefix `vs-ssh-`, because macOS limits a Unix socket path to 104 bytes.

Applies to: `scripts/install-sshd-recovery.py` (`main`)

### Liveness sentinel installation

#### The root receiver accepts no caller-controlled path or program

All remote paths are fixed under the root-only `/etc/vpn-liveness` tree. The receiver accepts no archive extraction, user path, user-controlled executable or root shell. It runs as root on the sentinel, so a caller-controlled path or executable would be a privilege escalation path.

Applies to: `scripts/install_liveness_sentinel.py` (`REMOTE_COMMON`, `REMOTE_STAGE`)

#### Only the owned temporary directory is canonicalized

The installer resolves its new `TemporaryDirectory` path with `Path.resolve()` and then sets mode `0700`. The macOS system temporary directory is under `/var`, a root-owned symlink. Resolving only the directory that the installer created keeps the later ancestry checks consistent without trusting other aliases.

Applies to: `scripts/install_liveness_sentinel.py`

#### Hidden key entry restores the terminal with `TCSAFLUSH`

After hidden private-key entry, the original terminal attributes are restored with `TCSAFLUSH`, not `TCSADRAIN`. `TCSAFLUSH` discards unread input, so leftover key characters are not echoed to the shell once echo is on again.

Applies to: `scripts/install_liveness_sentinel.py` (`_read_awg_private_key`)

#### The XHTTP profile is emitted with `--xhttp-only`

For the `ripdpi` format (`p1-xhttp`), the installer calls `emit-singbox.sh` with `--xhttp-only`. Xray consumes XHTTP independently of the official sing-box ECH and BBR recipient, so the installer must select that intermediate explicitly.

Applies to: `scripts/install_liveness_sentinel.py`

#### The receipt decides the installation outcome

The controller ignores an `InstallError` from the stage SSH call and waits for the receipt. A lost SSH session does not show whether the independent root job ran. The generation `receipt` action returns 3 only for `generation-uncommitted` and 75 for `busy`; corruption and recovery failures are refusals with exit 1. Only a positively identified absence can let the controller prepare a generation again, and busy means poll again.

Applies to: `scripts/install_liveness_sentinel.py` (`_wait_receipt` caller), `scripts/liveness_generation.py` (`receipt` exit codes)

### Installers

#### Only a newly created AWG command directory gets its mode set

When `COMMAND_DIR` already exists, the installer does not change or repair it; it must pass `validate_secure_directory` as found. A repair would silently accept and normalize a directory that the installer does not own. When the installer creates the directory, it sets mode `0755` with `fchmod` through an `O_NOFOLLOW` descriptor, because `mkdir` applies the process umask and does not guarantee the requested mode.

Applies to: `scripts/install-awg-client-tools.py`

#### Build workspace leaves before the tree gate

After the offline build of amneziawg-go, the installer removes the owned `vendor` directory before the source correction check and the shared whole-tree admission. `extract_vendor` and the archive's own pinned digest already protect the vendor archive. After the binaries are copied out, the amneziawg-go and amneziawg-tools checkouts are removed before `freeze_tree` and `tree_digest`. Checkouts are build workspace, not immutable runtime payload, and upstream source symlinks must never weaken the final tree gate.

Applies to: `scripts/install-awg-client-tools.py`

### Other operator tools

#### The maintenance catalog checks prepare's inputs offline

The catalog discovers each node's dependencies with `fleet.known_dependencies` and reads them locally. It must check the same inputs that `prepare` would use and never contact hosts.

Applies to: `scripts/maintenance_catalog.py`

#### The exposure review validates aliases before any process starts

The review controller resolves the exact `ANSIBLE_LIMIT` aliases from `generated.ini` with `select_hosts` once, before any snapshot or fence. This validates the strict inventory transport contract without starting an SSH or Ansible process.

Applies to: `scripts/network-exposure-review-controller.py`

#### A new cohort's tfvars is built in a temporary copy

The source tfvars is copied to a `mktemp` file beside the destination, rewritten there and then moved into place; the EXIT trap removes the temporary file. A failure must leave no destination file: a rerun would refuse it, and `scripts/blue-green.sh` could adopt it with blue's `server_name`.

Applies to: `scripts/new-cohort.sh`

#### The security issue gets a comment before its body changes

When the scan signature changes, the script adds an issue comment and then updates the body. Comments notify subscribers; a body edit alone does not reliably notify them.

Applies to: `scripts/notify-security-scan.cjs`

#### A failed withdrawal of rejected render output is ignored

When validation fails, `render` tries to empty the existing output. `ContractError` and `OSError` from that attempt are ignored, and the validation failure is still reported. An unsafe or unavailable output path cannot be withdrawn safely, and the categorical failure must still print.

Applies to: `scripts/observability-contract.py`

#### The protocol-liveness adapter timer is optional

`observability-protocol-liveness-adapter.timer` is an optional status unit. The adapter is opt-in, and its disabled role leaves no unit file, so its absence is not a failure.

Applies to: `scripts/observability-operator.py` (`OPTIONAL_STATUS_UNITS`)

#### An `...ignoring` line cancels the previous failure

When a role-guard output line starts with `...ignoring`, the last recorded failure is removed. Ansible prints `...ignoring` for a task with `ignore_errors`, and that failure did not fail the run.

Applies to: `scripts/observability-operator.py` (role-guard output parser)

#### The receipt path is checked before a notification is sent

An existing receipt path or a missing parent directory is refused before any notification is sent. A refusal after delivery would leave a delivered notification with no recorded receipt.

Applies to: `scripts/observability-operator.py` (drill receipt)

## Consequences

A change to these scripts must keep each ordering above: journal before rename, metadata before payload, receipt path check before delivery, mirror check before upload, alias validation before any process, and timer disable before retained-state preparation. Reordering any of them reopens an interruption window that leaves an unbounded grant, an unrecorded rename, an unrecorded notification or a periodic run on unprepared state.

Error and output paths must stay categorical. A new exception message, a new SOPS or emitter call, or a new argument that carries a URL, token or policy must follow the same rule: fixed categories on output, private files or stdin for material, no raw tool diagnostics.

The cron installer must keep its character and path checks for every value it embeds, keep secrets inside `sops exec-env` children, and refuse to replace a crontab that it could not read completely. If these checks are removed, a `%` or shell metacharacter changes the job, a secret lands in the crontab, or a partial read deletes the operator's other jobs.

The installers must not repair directories they did not create, must remove build workspace before the tree gate, and must keep a published command when rollback cannot complete. Without these rules, the tree gate admits upstream symlinks, a foreign directory is normalized, or a referenced command disappears.

## Alternatives considered

- A buffered stdin read for the rotation prompt: rejected, because it consumes answers that belong to `scripts/blue-green.sh`.
- `isinstance(..., int)` for ASN entries: rejected, because it accepts JSON booleans.
- Paginating the advisory list: rejected in favor of failing closed on a full page.
- Exiting when `qrencode` is missing: rejected, because the audit entry for the live grant would be skipped.
- Outbound tags as recipient link names: rejected, because they name the infrastructure.
- A log file in `/tmp`: rejected, because its name is predictable in a world-writable directory.
- Repairing an existing AWG command directory: rejected, because it accepts a directory the installer does not own.
- `TCSADRAIN` after hidden key entry: rejected, because unread key characters would be echoed to the shell.
- A body edit alone for the security issue: rejected, because it does not reliably notify subscribers.

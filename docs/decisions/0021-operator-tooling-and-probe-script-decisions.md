# 0021 — Operator tooling, ops CI and probe script decisions

> **Status:** Current · **Type:** decision · **Tier:** —

Status: Accepted — 2026-12-04

## Context

The operator scripts under `scripts/` include the staging observability acceptance and cleanup controllers, the operator maintenance, schedule and kit tools, the ops-repository CI host scripts, the promotion and plan helpers, the probe scripts, the protocol liveness evaluator, the vpnd mutation tree preparer and the public site checker. Some of their non-obvious choices were recorded only as source comments. The comment ban removed those comments. This record keeps the decisions that no other document holds. Subsystem notes that already exist stay in [the scripts design notes](../../scripts/DESIGN-NOTES.md), [the observability operations reference](../reference/observability-operations.md), [the ops workflows how-to](../how-to/ops-workflows.md) and [the protocol liveness reference](../reference/protocol-liveness.md), and are not repeated here.

## Decision

### Staging observability acceptance and cleanup

#### A completed machine row stays current when the owner observation fails

When the owner observation fails after the machine row completed and its receipt was written, the controller saves the journal with that row still current. The next invocation then binds a later owner observation to the same receipt. It does not repeat the fault, and it does not lose the fixed restoration evidence.

Applies to: `scripts/observability-staging-acceptance.py` (step runner, `_observations` failure path).

#### The pulled state bytes are the frozen cleanup identity

Cleanup binds the exact bytes that `state pull` returns. A workspace without state reads as the empty state document `{"version":4,"resources":[]}`. A binding to exact bytes detects any state change between the manifest freeze and the delete.

Applies to: `scripts/observability-staging-cleanup.py` (`_state_pull`).

#### The Hetzner account is bound by a credential fingerprint

For Hetzner, the account identity is the SHA-256 of the domain-separation prefix `hcloud-account-binding` and a NUL byte, followed by the API token. The controller proves authority over every frozen resource before it plans. The Hetzner API has no stable account-ID endpoint, so the controller binds the ambient account authority through this fingerprint. The domain prefix keeps the digest from matching a plain hash of the token.

Applies to: `scripts/observability-staging-cleanup.py` (`_account_identity`).

#### The manifest and the journal are read again before the receipt

After the provider applies and the absence checks, the controller reads the cleanup manifest and the acceptance journal again. It compares their parsed values and raw bytes with the first read and refuses with `cleanup authority changed during operation` on a difference. This detects a replacement of inputs that must stay immutable during long provider operations.

Applies to: `scripts/observability-staging-cleanup.py` (`execute_run`, before `build_receipt`).

#### A failed progress-file removal after the receipt is ignored

After the controller publishes the redacted terminal receipt, it suppresses a `CleanupError` from the removal of the progress file. The receipt is authoritative. A leftover internal progress file is safe to inspect or remove later, and it must not downgrade a provider absence that is already verified.

Applies to: `scripts/observability-staging-cleanup.py` (`execute_run`, after `_publish_fresh`).

### Operator maintenance, schedule and kit

#### The kit archive uploads in one B2 request

`rclone` runs with `--b2-upload-cutoff 512Mi`. The verified ciphertext is at most 257 MiB, so this cutoff guarantees one upload request and never a chunked upload.

Applies to: `scripts/operator-kit.py` (archive upload).

#### The drift job gets a cleanup grace instead of a kill

The scheduler sets the drift job limit to its budget plus `CLEANUP_GRACE_SECONDS` (300). [Fleet maintenance](../how-to/fleet-maintenance.md) gives the operator-visible behavior. The reason is the process structure: the drift child cancels itself at its own limit and cleans node plaintext, and its stages run in separate sessions. A kill of the child at the budget would orphan those stages and leave plaintext behind.

Applies to: `scripts/operator-schedule.py` (`CLEANUP_GRACE_SECONDS`, scheduled run).

#### The backup code digest binds every executed repository module

The schedule digest walk starts from `operator-schedule`, `operator-context` and `operator-kit`. It follows imports and module-level `module('<name>')` calls, and it skips calls inside functions and classes.

- `operator-kit` is a start point because `operator-context` loads it by path, inside a function, and runs it as a child process. The walk does not follow lazy loads inside functions, because those serve the drift job only.
- A module-level `module()` call executes another repository script at import time, so that script must be bound.
- The backup job runs `scripts/operator-context.py` with Python directly, not through Make. Make would add the Makefile and the fleet configuration to the code that the schedule digest binds.

Applies to: `scripts/operator-schedule.py` (`backup_code`, backup command).

#### A run is reported interrupted only when its lock is free

A recorded `running` job is reported `interrupted` only when the status command can take its job lock. On `BlockingIOError` the record stays as it is, because a held overlap lock means that the run is still active.

Applies to: `scripts/operator-schedule.py` (status).

#### Scheduler paths refuse newline, carriage return and percent

The configuration path, the repository root, the Python path and the `PATH` value are refused when they contain a newline, a carriage return or `%`. Cron treats `%` as a line break into standard input even inside shell quotes, so a rendered crontab line would change its meaning.

Applies to: `scripts/operator-schedule.py` (`render`).

#### launchd plists are published through a private staging directory

`~/Library/LaunchAgents` is created with mode 0700 only when it is missing. An existing directory keeps its mode, because a change could break other agents of the user. Each plist is written into a private temporary directory under `LaunchAgents` and then linked into place. `LaunchAgents` is commonly mode 0755, so a direct write would expose partial content to other users.

Applies to: `scripts/operator-schedule.py` (install on Darwin).

#### Backup outputs must not alias kit authority files

The backup identity and the backup ciphertext are refused when their `(st_dev, st_ino)` pair equals that of a selected kit entry file. An alias or a hard link would put working credentials or output into the backup.

Applies to: `scripts/operator_kit.py` (`selected`).

#### The kit refuses plaintext private keys of every PEM type

A kit file that contains `AGE-SECRET-KEY-` or any `-----BEGIN ... PRIVATE KEY-----` header (OpenSSH, PKCS#1, SEC1, PKCS#8) is refused. This refusal must be at least as broad as the snapshot refusal in `scripts/operator-kit.py`, so that no working private key enters the kit.

Applies to: `scripts/operator_kit.py` (`selected`), `scripts/operator-kit.py` (snapshot key check).

#### SOPS documents are never canonicalised

`metadata_bytes` refuses a mapping that contains a `sops` key. Such a document must be published byte for byte. SOPS authenticates the data order, so a new serialisation of encrypted output breaks its MAC.

Applies to: `scripts/operator_maintenance_io.py` (`metadata_bytes`).

#### The encrypted diagnostic is published before a cancellation is raised again

`encrypted_command` catches `KeyboardInterrupt` and `SystemExit` from the command, closes the `age` input and waits for the diagnostic, and only then raises the caught exception again. An interrupted run must still leave its authenticated diagnostic.

Applies to: `scripts/operator_maintenance_io.py` (`encrypted_command`).

#### Lexical parents are checked before the path is resolved

`read_owned` checks every lexical parent with `trusted_directory` before `path.resolve(strict=True)`, and then checks the resolved parents. `resolve()` can hide an untrusted alias in the original path.

Applies to: `scripts/operator_private.py` (`read_owned`).

#### Process group cleanup tolerates an empty or zombie-only group

`ProcessLookupError` from `killpg` is ignored: the group can be empty after the command exits, and the next state check still proves that no live member remains. On `PermissionError` the controller requires that every group member is a zombie. Darwin refuses a signal to a process group that holds only zombies, and the unreaped leader still reserves the group identity while the controller checks this.

Applies to: `scripts/operator_private.py` (process group cleanup).

### Ops CI host and receipts

#### The sentinel SSH config is removed with the CI key

In deploy mode the EXIT trap deletes `$HOME/.ssh/config` together with the work directory. The sentinel SSH config from `ops_deploy_promotion.py` names `$work/ci-ssh-key` as its `IdentityFile`. The trap removes that key, so the config must not outlive it.

Applies to: `scripts/ops-ci-host.sh`.

#### The CI step summary carries only categorical deploy output

The step summary receives only play recap lines for the target, the names of changed and failed tasks, and controller refusal lines of the form `deploy: <fixed message>` (a fixed character set, at most 160 characters). After a deploy, the script adds the `reason` of the SSH promotion failure receipt `baseline-failure.json` when it matches `[a-z][a-z-]{0,79}`. That reason is one fixed value from `FAILURE_REASONS` in `scripts/sshd-baseline-controller.py`. The step summary is visible outside the runner, and Ansible logs can contain values derived from secrets, so no other output leaves the runner. The receipt lives in the work directory that the EXIT trap removes, so the summary is the only place where its category survives for reconciliation.

Applies to: `scripts/ops-ci-host.sh` (`summarize`, baseline failure step).

#### Promotion inputs are copied to mode-0600 files

The CI runner copies the encrypted secrets document of the environment into the work directory with mode 0600 and passes that copy to `ops_deploy_promotion.py`, which writes its path into the promotion configuration. The deploy controller's promotion preflight reads that SOPS document only as a mode-0600 file owned by the user, and a Git checkout writes files with mode 0644, so the checkout path would be refused before any site write.

Applies to: `scripts/ops-ci-host.sh`, `scripts/ops_deploy_promotion.py`.

#### ops-receipts pushes use a pinned GitHub host key

`ops-receipts-remote.sh` points the ops checkout at the repository over SSH with the executor deploy key. `ssh` runs with `-F /dev/null`, `BatchMode`, `IdentitiesOnly`, `IdentityAgent=none` and `StrictHostKeyChecking=yes` against a private `known_hosts` file. No ambient identity and no trust on first use take part. The pinned key is the published GitHub ed25519 host key from the `ssh_keys` field of the GitHub meta API. Refresh it from that source when GitHub rotates the key.

Applies to: `scripts/ops-receipts-remote.sh`.

#### The sentinel SSH target user takes precedence over the inventory user

A sentinel `ssh_target` has the form `[user@]alias`. A user in the target wins over the inventory user. This is the precedence that `ssh` itself applies to `user@host` and a configured `User`, so the rendered config behaves as an operator expects.

Applies to: `scripts/ops_deploy_promotion.py` (sentinel SSH config).

#### A malformed promotion template error names only the file

A `KeyError`, `TypeError` or `AttributeError` from a malformed `promotion.json` template is reported only as the template path and `malformed template`. The template sits beside decrypted secret inputs, so the exception text could print a value into CI logs.

Applies to: `scripts/ops_deploy_promotion.py` (`main`).

### Plans and promotion intent

#### The plan snapshot path is resolved physically

`policy-plan.sh` resolves its private work directory with `pwd -P` before it passes the plan path to `terraform-env.sh`. Terraform changes its working directory to the provider root, so a relative or symlinked path would no longer name the snapshot.

Applies to: `scripts/policy-plan.sh`.

#### The saved plan is removed after apply only when it is unchanged

After a successful apply, the source plan file is deleted only when it is byte-identical to the applied snapshot. An applied plan is stale and can hold credentials that the provider generated. A file that changed since the snapshot is a different plan and is kept.

Applies to: `scripts/policy-plan.sh`.

#### The promotion intent is compact canonical JSON and the mapping embeds it

`intent.json` and `deployment-inputs.json` are serialised with sorted keys, the separators `,` and `:`, and one trailing newline. Unbound retirement refuses any other encoding of the intent. `deployment-inputs.json` maps the target inventory alias to the intent object itself, not to the path of `intent.json`, because the deploy controller consumes the intent object as the alias value.

Applies to: `scripts/prepare-disposable-promotion-intent.py` (`_publish`, `prepare`).

### Probes

#### Probe and maintenance errors are categorical only

The probe and maintenance entry points report a fixed category and no exception text:

- `operator-maintenance.py` reports any exception other than `Refusal` as `operation-refused`. Dependency exceptions can include private paths and captured command output.
- `payload_probe_content.py` reports `ValueError`, `OSError` and `SubprocessError` as `error_kind: probe-error` with no message. Exception text can carry operator input, local paths or remote content, and the JSON diagnostics are public.

Applies to: `scripts/operator-maintenance.py` (`main`), `scripts/payload_probe_content.py` (`main`).

#### The payload probe bounds curl with its own deadline and byte cap

`transfer()` reads the curl output with its own deadline (the timeout plus 2 seconds) and stops at the expected size plus 128 bytes. It kills curl when either limit is reached, in addition to the curl `--max-time` and `--max-filesize` options. A chunked or false-length response can pass `--max-filesize` on curl releases without streaming size caps. The local byte budget bounds it on every curl version.

Applies to: `scripts/payload_probe_content.py` (`transfer`).

#### probe-asn resolves IPv4 through a portable fallback chain

`resolve_ipv4` tries `getent`, then `dig`, then `host`, then Python `socket.gethostbyname`, and takes the first IPv4 result. `getent` is Linux-only, and the probe must also run on macOS operator machines.

Applies to: `scripts/probe-asn.sh` (`resolve_ipv4`).

#### probe-asn selects one origin record deterministically and checks record shapes

The origin lookup returns one record per announced covering prefix, in no fixed order, with five pipe-separated fields; a multi-origin record lists several ASNs in its first field. The script selects the most specific prefix and the lowest origin ASN, so repeated runs agree. The AS lookup must return five pipe-separated fields, and field 1 must equal the selected origin ASN. Any other shape (no data, a truncated line, a format change) is a lookup failure, so a format change cannot produce a wrong row.

Applies to: `scripts/probe-asn.sh` (origin and AS lookups).

#### The SNI survival probe requires a timeout binary

The probe refuses to run without `timeout` or `gtimeout` (coreutils on macOS). The `blocked` verdict depends on a silent in-path drop that reaches a timeout. Without a bounded runtime, `openssl s_client` hangs instead of returning a verdict.

Applies to: `scripts/probe-sni-survival.sh`.

#### SNI survival is detected only by a returned certificate PEM

A variant counts as `survived` only when the `openssl s_client` output contains `-----BEGIN CERTIFICATE-----`. Do not match `Verify return code:` or `SSL-Session:`. The PEM appears only when the endpoint completed enough of the handshake to send its certificate. `openssl` prints both trailer lines also after a fully failed handshake, for example against a port without TLS, which would give a false `survived`.

Applies to: `scripts/probe-sni-survival.sh` (`classify_sni`).

### Probing summary

#### Xray probing events have two log shapes

An Xray `access.log` line counts as a probing event when it has a `YYYY/MM/DD HH:MM:SS` timestamp and contains either a standalone `rejected` token (a VLESS-layer `AccessRejected`) or a bracketed tag whose last word is `block`, such as `[... -> block]` (a blackhole detour). These are the two Xray log shapes for refused and blackholed connections. Other lines are ordinary traffic.

Applies to: `scripts/probing-summary-remote.py` (`XRAY_EVENT_RE`).

#### Probing reports stay private and carry no address in their name

The report is written on the operator workstation under `${XDG_STATE_HOME:-~/.local/state}/vpn-provision/reports/` with mode 0600, outside the repository. Its name is `probing-<provider>-<env>[-explicit-host]-YYYY-MM-DD.md`. When `IP` is given, the fixed suffix `-explicit-host` keeps the report from overwriting the primary node report, and the suffix holds nothing derived from the address. A node address therefore cannot reach a commit or a shared file through this path.

Applies to: `scripts/probing-summary.sh`.

#### The report mode is reset on every run

The script runs `chmod 0600` on the report even though `umask 077` is set. The umask applies only at creation. A report that an earlier script version created can exist with a wider mode, and truncation keeps that mode.

Applies to: `scripts/probing-summary.sh`.

#### The aggregator runs from standard input and the report is fetched separately

The aggregator is piped to `sudo python3 -` over SSH standard input, and its standard output is discarded. A second SSH call fetches the report with `sudo cat`. A copy to the remote `/tmp` followed by `sudo python3 /tmp/<script>` is a root time-of-check to time-of-use race on a world-writable directory; standard-input execution writes no remote file. One combined call (`python3 - && cat`) would put the aggregator status lines in front of the Markdown report.

Applies to: `scripts/probing-summary.sh`, `scripts/probing-summary-remote.py`.

### Protocol liveness and spare promotion

#### A missing liveness configuration keeps the OTP pending

When the pending OTP is bound to protocol liveness and `LIVENESS_CONFIG` is missing, `promote-spare` exits without deleting the OTP or its context. A missing configuration is an operator input error like the other missing inputs. The OTP stays valid for a retry with the configuration, and no new watcher cycle is necessary.

Applies to: `scripts/promote-spare.sh`.

#### The remote probe deadline adds 20 seconds to the probe budget

The remote deadline is the probe deadline for the required profiles of the sentinel policy (`probe_timeout_seconds`, default 15) plus 20 seconds. SSH connection setup and the fixed remote startup must not use the probe budget. Otherwise a slow SSH connection becomes a false probe timeout.

Applies to: `scripts/protocol-liveness.py` (`remote_probe_deadline`).

#### An unreadable decision state means no prior evidence

`record_state` treats a missing, unreadable or unparsable `decision-state.json` as an empty previous state. The state is advisory only. An absent state cannot grant rotation; it only restarts the candidate streak.

Applies to: `scripts/protocol-liveness.py` (`record_state`).

### vpnd mutation tree

#### Delivery artifact tests are excluded from mutation runs

Mutation runs pass `--ignore` for each of `vpnd/tests/test_delivery_installer.py` and `vpnd/tests/test_delivery_builder.py` that exists. Those tests run in the ordinary and package lanes. Offline distribution acceptance seals out mutation tooling on purpose, and instrumented source imports mutmut, so a mutation run can never satisfy that artifact gate.

Applies to: `scripts/prepare-vpnd-mutation-tree.py`.

#### The mutation tree uses the package resource layout of the distribution

The mutation tree copies `vpnd/templates/recipient.html` and `docs` into `vpnd/src/vpnd/data` of the scratch tree, the package resource layout of the distribution build. The projected `src` layout changes resource anchors that are relative to the checkout. mutmut copies the package data beside the instrumented modules before it runs tests, so resources resolve as in an installed package.

Applies to: `scripts/prepare-vpnd-mutation-tree.py`.

#### `mutants/src` exists before mutmut starts Python

The preparer creates the `PYTHONPATH` directory `mutants/src` and the `mutants/vpnd/src` symlink before the interpreter starts. Otherwise Python caches a `None` path importer for the missing directory, and during mutmut statistics collection imports fall through to the data-only `vpnd` namespace of the repository.

Applies to: `scripts/prepare-vpnd-mutation-tree.py`.

### Public site check

#### The comparison includes the rendered nginx-xhttp goldens

The bundled trees compared with an operator site are the rendered nginx-xhttp public-site snapshot goldens and the served file trees of `nginx-xhttp` and `reality-self-steal`. The nginx-xhttp site is a template, so its rendered text exists only in the snapshot goldens, which `make snapshot-check` keeps current.

Applies to: `scripts/public_site.py` (`BUNDLED_TREES`).

#### The similarity limit and its minimum sample come from measurement

[The public site how-to](../how-to/public-site.md) states the 10 percent limit on shared 8-word sequences. The limit comes from the measured values in `tests/unit/test_public_site_bundle.py`: copies score above 0.7 and independent text scores 0.0, so 0.10 separates them with a wide margin. Pages with fewer than 20 eight-word sequences are excluded from the ratio, because short pages such as error pages or link lists give no meaningful ratio.

Applies to: `scripts/public_site.py` (`SIMILARITY_LIMIT`, `MIN_SHINGLES`).

## Consequences

A change to these scripts must keep each listed property, or it must replace this record with a new one. The controllers stay fail-closed: state, manifest and account bindings are exact; journals keep a row current until its evidence is complete; and a cleanup or cancellation path never removes evidence that is already verified. Output that leaves the operator machine or the CI runner stays categorical: a change that prints exception text, Ansible values, template errors or node addresses leaks private data into public logs, summaries or file names. Scheduler, kit and plan helpers depend on exact file identities and modes: if a check is removed, a hard link, a widened mode, an untrusted parent or a `%` in a crontab path can expose credentials or change the scheduled command. Probe verdicts depend on bounded runtimes and strict wire shapes; a relaxed match produces false `survived`, false timeouts or wrong ASN rows. The mutation tree layout and the public site thresholds are tied to their tests; a change to one needs the matching test change.

## Alternatives considered

- A chunked B2 upload: refused, because the 512 MiB cutoff keeps the bounded archive in one request.
- A kill of the drift child at its budget: refused, because it orphans stages in separate sessions and leaves node plaintext.
- Running the scheduled backup through Make: refused, because Make adds the Makefile and fleet configuration to the bound code.
- A direct plist write into `LaunchAgents`: refused, because the directory is commonly readable by other users.
- A copy of the probing aggregator to the remote `/tmp`: refused, because it creates a root time-of-check to time-of-use race.
- One SSH call for the aggregator and the report: refused, because status lines would enter the report.
- Matching `Verify return code:` or `SSL-Session:` for SNI survival: refused, because `openssl` prints them after a failed handshake.
- Trusting curl `--max-filesize` alone: refused, because some curl releases do not cap streamed bodies.

The source comments recorded no other alternatives.

# 0022 — Operator script transaction, validation and CI selection decisions

> **Status:** Current · **Type:** decision · **Tier:** —

Status: Accepted — 2026-12-04

## Context

The operator scripts under `scripts/` build public site bundles, run the real-VPS AWG/NAT evidence lane, validate and monitor REALITY targets, run executable recovery, render the Ansible inventory, renew the self-steal certificate, restore Terraform state, rotate SOPS documents, select CI checks and serve the payload probe. Some of their non-obvious choices were recorded only as source comments. The comment ban removed those comments. This record keeps the decisions that no other document holds. Subsystem notes that already exist stay in [the scripts design notes](../../scripts/DESIGN-NOTES.md), [the public site how-to](../how-to/public-site.md), [REALITY target monitoring](../reference/reality-target-monitoring.md), [the real-VPS AWG/NAT lane](../how-to/ci-real-vps-awg-nat.md) and [executable recovery](../how-to/executable-recovery.md), and are not repeated here.

## Decision

### Public site bundles

#### Byte-identical files count as copies only from 200 bytes

The check refuses a file that is byte-identical to a bundled or peer file only when the file has at least 200 bytes. Two unrelated sites can both hold a three-line `robots.txt`. A shared larger file is a copy.

Applies to: `scripts/public_site.py` (`MIN_IDENTICAL_BYTES`, `check`).

#### The archive cap equals the deploy controller read limit

The build refuses a `backlog.tar.gz` above 4 MiB. The deploy controller reads no site file above that size, so a larger archive can never deploy. Change both limits together.

Applies to: `scripts/public_site.py` (`MAX_ARCHIVE_BYTES`), `scripts/public_site_inputs.py`.

#### Live page markup allows only plain named fields

A live page markup format string may use only plain named replacement fields, with no format spec and no conversion. A format spec can contain another replacement field and an unbounded width, so operator-supplied markup could otherwise expand the output without limit.

Applies to: `scripts/public_site.py` (`validate_live`).

#### The backlog archive is incremental and reproducible

Each tar member is stored only in the first generation that changes it, so generation `n` is the overlay of members `0` to `n`. The gzip header time is fixed at 0. Incremental storage keeps the archive small. The fixed header time keeps the archive and its digest identical for identical input.

Applies to: `scripts/public_site.py` (`build`).

#### An empty directory argument is refused

A directory argument that is empty or only whitespace is refused. An unset Make variable arrives as an empty string, and `Path('')` resolves to the current directory, so the command would otherwise operate on the checkout.

Applies to: `scripts/public_site.py` (`named_path`).

### Real-VPS AWG/NAT evidence lane

#### Local rotation state survives an unconfirmed rollback

When `prepare` or `commit` fails and the following `rotation rollback` call also fails, the runner raises the error and does not clear the local rotation state. The failed call may have reached the server, so remote state is uncertain. The kept backups let the next invocation reconcile instead of guessing.

Applies to: `scripts/real-vps-awg-nat-rotation.py` (`prepare`, `finalize`).

#### The outcome record is the durable commit point

On `acknowledge`, the server atomically writes the committed outcome record before it removes the pending, previous and transaction files. Reconciliation can then prove the commit even when the SSH response or the cleanup is lost.

Applies to: `scripts/real-vps-awg-nat-server.py` (`rotation`).

#### Rollback writes an intent record before it acts

The server writes a rollback intent record before it restores the previous configuration. Without the intent, an interrupted rollback looks the same as an ordinary prepared transaction, because the live configuration is the previous generation in both cases.

Applies to: `scripts/real-vps-awg-nat-server.py` (`rotation`, `finish_server_rollback`).

#### An unreadable state temporary is discarded

A state temporary file with safe metadata that fails to read, parse or validate is unlinked and treated as absent. A temporary with unsafe metadata still fails closed. The fixed private temporary name is owned only under the lane lock, so a truncated write from before the rename is not evidence.

Applies to: `scripts/real-vps-awg-nat.py` (`_recover_state_temporary`).

#### Retained manifests are read without an age cutoff before archiving

The upgrade pass and the recurring state record first read the retained `pending-initial.json` and `latest.json` with `max_age_seconds = 2**63 - 1`. A manifest from an older source generation is then archived. Only a manifest from the current source must pass the recurring pair age limit. Unsafe, malformed, non-PASS and future-dated state still fails closed. A valid older generation must not block a newly installed source forever because it aged past the freshness window.

Applies to: `scripts/real-vps-awg-nat.py` (`prepare_retained_state`, `record_recurring_state`).

#### The upgrade pass recovers temporaries together with their anchors

The upgrade pass recovers or archives `.pending-initial.json.tmp` and `.latest.json.tmp` together with their anchor file. Current-generation temporaries stay in place, and the canonical record path recovers them. A crash between the fsync of a temporary and its rename leaves the temporary beside its anchor. If the pass archived the anchor alone, the next lane run would raise an ambiguous-recovery error against an anchor that no longer exists.

Applies to: `scripts/real-vps-awg-nat.py` (`prepare_retained_state`).

#### Preflight failure evidence holds fixed categories only

The local runner writes a preflight failure record that holds only the reason category, the start time and a process-derived invocation ID. Every other field is a fixed value or a zero placeholder. It writes that record before the installed Python runner and its source checkout are trusted.

Applies to: `scripts/run-real-vps-awg-nat-local.sh` (`emit_preflight_failure`).

#### The handoff wait gets only the remaining unit deadline

The handoff wait budget is the `TimeoutStartSec` of the repository unit file (default 1800 seconds) minus the deploy, recovery and probe timeouts from the configuration, a fixed 300-second reserve and the elapsed time, capped at 300 seconds. When the configuration cannot be read, the budget is 300 seconds. A budget of zero or less fails closed as `PREREQUISITE_MISSING`. The systemd unit owns the whole invocation deadline, and the installed unit is byte-verified against the repository copy. The handoff wait is the only pre-lane phase that the script controls, so it must not spend the full request validity window on top of the lane budgets and risk a `SIGKILL` during a durable write. The reserve covers source archiving and hashing, handoff consumption, manifest validation, recurring-state recording and hook-call overhead outside the phase budgets.

Applies to: `scripts/run-real-vps-awg-nat-local.sh`, `scripts/systemd/ripdpi-real-vps-awg-nat.service`.

#### The validated client binary directory leads `PATH`

The runner prepends the validated client binary directory to `PATH`. Command lookup and exec in the runner then resolve the same immutable directory that was validated earlier. The lane lock serializes authorized toolchain swaps.

Applies to: `scripts/run-real-vps-awg-nat-local.sh`.

### REALITY target validation and monitoring

#### An invalid persisted strike date restarts the count

An unparseable persisted date restarts the unhealthy strike count at 1. Corrupt state must never extend a strike streak toward an alert.

Applies to: `scripts/reality_target_monitor.py` (`next_strike`).

#### Validation tests an X25519-only handshake

The TLS worker first performs a TLS 1.3 handshake restricted to the X25519 group and reports `x25519_unavailable` when only an unrestricted handshake succeeds. REALITY clients offer only X25519. A target that cannot take that key share answers the real client with a different handshake, for example a HelloRetryRequest, which an observer can distinguish.

Applies to: `scripts/reality_target_validation.py` (TLS worker).

#### Owned name resolution is reported, not refused

In `owned-public` mode the validator reports whether the SNI name resolves to the public endpoint (`matches`, `elsewhere` or `unresolved`) but does not refuse a mismatch. Borrowed targets are not checked. The filter compares the addresses of the SNI name with the server address, so an owned name must resolve to the endpoint before the owned identity is promoted. A borrowed target fails that comparison by construction. Test fixtures cannot own public DNS, so the operator requires `matches` before promotion instead of the validator refusing.

Applies to: `scripts/reality_target_validation.py` (`collect`).

#### The overused-domain filter is discovery-only

The overused-domain expression in the scanner is a discovery-time popularity heuristic. It stays separate from the TLS and HTTP hygiene checks of the shared validator. Popularity of a candidate SNI is a ranking signal, not a validity property. In the shared validator it would make point-in-time and recurring validation reject a target for a reason that is not hygiene. [Decision 0026](0026-terraform-policy-and-secrets-example-decisions.md) lists the criterion itself.

Applies to: `scripts/scan-reality-targets.sh` (`OVERUSED_RE`), `scripts/reality_target_validation.py`.

#### Scanner ASN lookups are limited to the top candidates

ASN annotation and the `AVOID-ASN` and `ASN-mismatch` (against `VPS_ASN`) status marks run only for the first `TOP` filtered candidates (default 5). Each lookup is a separate whois query per address, which is slow. Over a full CIDR or crawl scan it would make the tool impractical.

Applies to: `scripts/scan-reality-targets.sh`.

### curl configuration

#### curl ignores the operator curlrc

The state restore runs curl with `-q` (`--disable`) as its first argument, and the target validator runs ordinary curl as `curl --disable`. The curl-impersonate path parses the pinned profile script for its arguments and runs `[binary, --disable, *args]` directly instead of the wrapper script. curl reads `~/.curlrc` unless `--disable` is the first argument, and an operator curlrc could weaken TLS trust or trace a signed request. Only the exact pinned profile reaches the profile parser.

Applies to: `scripts/reality_target_validation.py` (`pinned_client`, `http`), `scripts/restore-tf-state.py` (`s3_request`).

### Recovery and retirement

#### Recovery retries reuse the original migration approval

The migration approval digest is stored once in the encrypted journal. Every retry passes it again through the canonical `prepare`. A retry must never grant a fresh migration approval.

Applies to: `scripts/recovery.py` (`recover`).

#### Unexpected exceptions print only a category

Recovery prints only a generic retain-journal message and exits 2 for an unexpected exception or an interrupt. Unbound staging retirement prints only `retirement-internal`. Exceptions from private child processes, provider APIs or local dependencies can contain credentials, payloads, paths, command output or decrypted values.

Applies to: `scripts/recovery.py` (`main`), `scripts/retire-unbound-staging-client.py`.

#### A registry entry equal to its pending entry is a recoverable crash

A sentinel registry entry that equals a still-pending entry is treated as not yet published. Registry publication comes before pending deletion, so this state is a crash between the two steps, and the fixed installer reconciles the same generation.

Applies to: `scripts/recovery_promotion.py` (`finalize`).

#### An empty recovery plan requires a proven server

A saved plan without a server resource change is admitted only when state already proved the node and the plan has an empty `resource_changes` list. Otherwise recovery could accept an empty plan for a node that does not exist.

Applies to: `scripts/recovery_provider.py` (`review_plan`).

#### Recovery passes the reviewed Terraform selectors to nested Make

For `init`, `plan`, `apply` and `inventory`, recovery passes `TF_BACKEND_ROOT` and `TFVARS_ROOT` explicitly to the nested Make call. Isolated recovery does not load the operator fleet configuration, so the reviewed selectors must win over a different operator default.

Applies to: `scripts/recovery_runtime.py` (`make`).

#### Recovery removes the root saved plan

After recovery copies the saved plan into the journal, it deletes the root `<env>.tfplan`. The journal copy is the only approval. A stray root plan would feed a later `make apply`.

Applies to: `scripts/recovery_runtime.py` (`plan`).

#### A lost deploy acknowledgement is reconciled by verification

When the previous deploy attempt had the same inputs, recovery runs verification again. Success completes the phase. Failure is diagnostic only, and the deploy is retried. A deploy whose acknowledgement was lost may have succeeded, but a failed gate must never count as completion.

Applies to: `scripts/recovery_runtime.py` (`converge`).

### Inventory rendering

#### Admin SSH public keys are read through `nonsensitive()`

The renderer evaluates `nonsensitive(var.admin_ssh_public_keys)`. Terraform marks the variable sensitive, but it holds only public keys. Without `nonsensitive()` the console evaluation cannot print the value for the inventory.

Applies to: `scripts/render-inventory.sh`.

#### JSON host variables are single-quoted as a whole

JSON list host variables, such as `admin_ssh_public_keys`, `allowed_ssh_cidrs` and `vpn_service_addresses`, are wrapped in single quotes as a whole in the INI inventory. The Ansible INI inventory plugin splits host variables with `shlex` before Python literal parsing. Quoting the complete value keeps the inner string quotes, so Ansible receives a list and not a malformed string.

Applies to: `scripts/render-inventory.sh`.

#### The observability topology drops the listener address family

The observability topology removes the `family` field and null values from the public listeners. The topology names listeners only. The address family belongs to the firewall contract.

Applies to: `scripts/render-inventory.sh`.

#### The inventory is published atomically with its mode

The renderer writes the inventory to a temporary file in the target directory and renames it into place. The temporary file copies the mode of the existing file (`cp -p`) or gets the umask default (`0666 & ~umask`) when no file exists. Readers such as Ansible and `destroy.sh` see either the old or the new inventory, never a partial one. `mktemp` creates mode `0600` files, and the rename must keep the mode that a truncating write would have kept.

Applies to: `scripts/render-inventory.sh`.

### Release inputs

#### A vmagent release moves the sender and relay pins together

A vmagent release input writes both `observability_agent` and `observability_control_plane.relay` from the same verified vmutils release. The collector relay uses the same verified archives as the sender.

Applies to: `scripts/release-inputs.py` (`role_variables`).

### Self-steal certificate renewal

#### A renewed certificate needs at least 40 days of lifetime

A renewed self-steal certificate must have at least 40 days of lifetime, and renewal starts 30 days before expiry. The issuing CA is shortening certificate lifetimes. The minimum must stay below the issued lifetime, or every renewal is refused.

Applies to: `scripts/renew-self-steal-cert.py` (`MIN_NEW_LIFETIME`, `RENEW_BEFORE`).

#### SAN names are parsed from `openssl x509 -text`

SAN names come from the `openssl x509 -noout -text` output. The `-ext` option is missing from the LibreSSL that macOS ships. `-text` works with both OpenSSL and LibreSSL.

Applies to: `scripts/renew-self-steal-cert.py` (`dns_names`).

#### lego gets an extended Vultr DNS propagation wait

lego runs with `VULTR_PROPAGATION_TIMEOUT=600` and `VULTR_POLLING_INTERVAL=10`. Vultr publishes DNS records slowly, and the default 60-second propagation wait fails.

Applies to: `scripts/renew-self-steal-cert.py` (`renew`).

### Subscription port resolution

#### A subscription block replaces the earlier one

The resolver takes the `subscription` dictionary of the highest-precedence group whole. Ansible replaces a dictionary at higher precedence and does not inherit single keys from a lower group. The resolver must match that behaviour.

Applies to: `scripts/resolve-subscription-port.py` (`bootstrap_grant`).

### Terraform state restore

#### The state key pair refuses quotes and whitespace

The restore refuses an access key pair that contains quotes, backslashes or whitespace. The pair is written into a quoted curl configuration value on standard input, so those characters would break or inject into that configuration.

Applies to: `scripts/restore-tf-state.py` (`s3_request`).

#### State requests have bounded timeouts

curl runs with `--connect-timeout 30` and `--max-time 300`. A stalled request must not hold the restore lock without limit.

Applies to: `scripts/restore-tf-state.py` (`s3_request`).

#### The version listing is parsed with the standard library

The versions listing is parsed with `xml.etree.ElementTree`. The listing comes from the configured bucket over TLS, and expat refuses entity expansion, so `defusedxml` is not necessary.

Applies to: `scripts/restore-tf-state.py` (`versions`).

#### `SIGTERM` becomes `SystemExit`

`SIGTERM` is mapped to `sys.exit(143)`. The default `SIGTERM` action ends the process without the `finally` block that releases the restore lock.

Applies to: `scripts/restore-tf-state.py` (`main`).

#### The lock PUT carries a SHA-256 checksum

The conditional lock PUT (`If-None-Match: *`) sends an `x-amz-checksum-sha256` header. Object Lock buckets require a checksum for this conditional PUT.

Applies to: `scripts/restore-tf-state.py` (`state_lock`).

#### The restore lock is released by its ID

The restore releases its lock with `force-unlock -force <lock_id>`. The backend validates the lock ID before it deletes the lock. A lost PUT response or an interrupted restore can leave a lock, and that lock stays recoverable by the same ID.

Applies to: `scripts/restore-tf-state.py` (`state_lock`).

#### The state push runs with `-lock=false`

The restore pushes the restored state with `state push -lock=false`. The restore already holds its own lock record on the backend lock object, and that lock covers the pull, the push and the readback. A push that tried to take the backend lock again would find the restore's own lock.

Applies to: `scripts/restore-tf-state.py` (`push_and_verify`).

#### The workspace is initialized again before state access

The restore runs `init -reconfigure` before it reads or writes state. This binds the workspace to the backend file that the selected version came from.

Applies to: `scripts/restore-tf-state.py` (`restore`).

### SOPS document rotation

#### Rewrite scripts take the shared writer lock and restore a backup

`rotate-secrets.sh` and `rotate-cohort-token.sh` take the writer lock `<SOPS file>.new-client.lock` that device issuance, token issuance and retirement share. Each takes a backup copy before its edits, and the EXIT trap restores it on any failure or interrupt. A backup copy left by a killed run makes the next run refuse until the operator chooses the right file. `sops updatekeys`, `sops rotate` and the individual `sops set` edits each rewrite the encrypted document. A run beside another writer transaction could bring back or lose a completed client change. A partial run must not leave a half-edited document.

Applies to: `scripts/rotate-secrets.sh`, `scripts/rotate-cohort-token.sh`.

#### Cohort token values travel only through pipes

Cohort token values stay in unexported shell variables and reach `sops set --value-stdin` only on standard input, written by the `printf` builtin. They never appear in argv, the environment or output. argv and the environment are visible to other processes, and output reaches logs.

Applies to: `scripts/rotate-cohort-token.sh`.

#### A placeholder cohort token is not kept in the overlap slot

A `REPLACE_WITH_` placeholder token, in any letter case, is treated as absent, so the rotation issues a first token and does not move the placeholder to `previous_cohort_token`. A placeholder already in `previous_cohort_token` is removed together with its expiry. A copied example placeholder is public text. The settings assertion in [decision 0029](0029-unit-test-contract-decisions.md) refuses it in both slots.

Applies to: `scripts/rotate-cohort-token.sh`.

### CI check selection

#### Job names are matched as prefixes

`JOB_NAMES` maps each selectable check to the job name prefix that the GitHub Actions API reports, and the selector matches with `startswith`. A matrix or reusable workflow appends its own suffix, so an exact match would mark those jobs missing. The map is used only to decide whether a main push may reuse a selective PR run.

Applies to: `scripts/select-ci-checks.py` (`JOB_NAMES`, `reused_plan`).

#### Inert paths and root files are not script consumers

The script graph ignores a script name that appears in `docs/`, `openspec/`, `.agents/`, `.claude/`, `tests/snapshot/`, `tests/fixtures/`, `tests/stubs/` or `templates/ops-repo/`. Except for the `Makefile`, it also skips root-level files and `.github` files outside `workflows/` and `actions/`. These paths hold prose, data, stubs, repository settings or local hooks, never a CI consumer. `templates/ops-repo/` is copied into the private ops repository and runs only there.

Applies to: `scripts/select-ci-checks.py` (`MENTION_INERT`, `script_graph`).

#### Only `test_*.py` modules can be portable

A file under `tests/unit` whose name does not start with `test_`, such as `conftest.py` or a package file, is always native-reachable. pytest loads these files for every test, native tests included, so a change to them is never portable-only.

Applies to: `scripts/select-ci-checks.py` (`portable_unit_tests`).

#### An unreadable tracked path is skipped

A tracked path that raises `OSError` on read is skipped and does not fail the graph. Such a path is deleted in the working tree or is a directory symlink, and neither can name a script.

Applies to: `scripts/select-ci-checks.py` (`script_graph`).

#### The text after a Makefile rule colon is both mention and make call

The text after the colon of a Makefile rule goes into the mentions of the rule and into its make-call words. That text can hold prerequisites, a target-specific variable or an inline recipe, so it can both name a script and run make.

Applies to: `scripts/select-ci-checks.py` (`script_graph`).

#### A Makefile variable assignment ends the current rule

A matched Makefile variable assignment clears the current rule list. A tab-indented continuation of the variable value must not count as part of the recipe of the rule above.

Applies to: `scripts/select-ci-checks.py` (`script_graph`).

#### Top-level `tests/` helpers select native

A file directly under `tests/` that consumes a changed script selects the native component. Top-level files under `tests/` are shared helpers that native suites import.

Applies to: `scripts/select-ci-checks.py` (`consumers`).

#### A reached Make target selects vpnd

When the script graph reaches a Makefile target, the selector adds `python-vpnd`. vpnd runs Make targets by name, so a change to any target can change vpnd behaviour.

Applies to: `scripts/select-ci-checks.py` (`consumers`).

#### A deleted unit test keeps its native consumers

The portable set comes from the working tree of the merge commit. A deleted `tests/unit` module is not in it and still selects native. A deleted path is absent from the tested tree and cannot be proven portable.

Applies to: `scripts/select-ci-checks.py` (`portable_unit_tests`, `plan`).

### Payload probe origin

#### Each keep-alive request gets its own deadline

For every request after the first on a connection, the server cancels the 10-second deadline timer and starts it again. Keep-alive lets a client reuse one connection, and each request must be bounded on its own.

Applies to: `scripts/serve-payload-probe.py` (`respond`).

#### Socket errors on a closed connection are ignored

An `OSError` from `shutdown` at the deadline, or from sending the 400 error reply, is ignored. A connection that is already closed already satisfies the deadline, and the deadline or the peer can close the socket before the error reply is written.

Applies to: `scripts/serve-payload-probe.py` (`expire`, `respond`).

## Consequences

- Public site limits must stay coupled: a change to the archive cap must change the deploy controller read limit too, or valid bundles fail to deploy. A format spec in live markup, or a variable gzip header time, breaks the output bound or the reproducible digest.
- The AWG/NAT rotation must keep local recovery material whenever remote state is uncertain, must write the outcome record before cleanup and the rollback intent before restore, and must recover temporaries together with their anchors. If one of these orders changes, an interrupted run can no longer be reconciled and the lane fails with an ambiguous-recovery error.
- The local runner must keep its handoff wait inside the unit deadline. A longer wait can let systemd kill the runner during a durable write.
- Recovery must keep one approval per bound phase, delete the root saved plan, pass the reviewed selectors to nested Make and never count a failed gate as completion. If one of these is removed, an unreviewed plan or a stale selector can reach a real provider.
- Diagnostics from recovery, retirement and validation stay categorical. A new error path must not print exception text, target names or child output.
- The inventory renderer must keep the INI quoting, the atomic rename and the file mode. Without them Ansible reads malformed lists, or a reader sees a partial inventory.
- The state restore must keep curl free of the operator curlrc, keep its timeouts, its `SIGTERM` handling and its lock release by ID. Otherwise a stalled or killed restore leaves a lock that holds the workspace. Without the checksum the lock PUT fails on an Object Lock bucket, and a push that takes the backend lock again collides with the restore's own lock.
- SOPS rewrite scripts must take the shared writer lock and keep their backup. Without them, concurrent transactions can lose a client change.
- The CI selector must keep its broad textual closure: a false positive only selects more CI, but a missed consumer skips a required check.

## Alternatives considered

- An exact job-name match for PR run reuse. Rejected because matrix and reusable workflows append a suffix, so their jobs would look missing.
- Folding the overused-domain filter into the shared REALITY validator. Rejected because popularity is not a hygiene property and would make validation refuse valid targets.
- Refusing an owned-name resolution mismatch in the validator. Rejected because test fixtures cannot own public DNS; the operator checks `matches` before promotion.
- Parsing the S3 version listing with `defusedxml`. Rejected because the listing comes from the configured bucket over TLS and expat already refuses entity expansion.
- Running the curl-impersonate wrapper script directly. Rejected because the wrapper cannot guarantee that `--disable` is the first argument.
- Parsing SAN names with `openssl x509 -ext`. Rejected because the LibreSSL on macOS does not have the option.

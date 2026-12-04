# 0033 — vpnd CLI and remaining unit test decisions

> **Status:** Current · **Type:** decision · **Tier:** —

Status: Accepted — 2026-12-04

## Context

This record covers the `vpnd` convenience CLI in `vpnd/src/vpnd/`, its tests in `vpnd/tests/`, and the pytest suites in `tests/unit/` from `test_warp_pin_contract.py` to `test_xray_xhttp_only.py`. The CLI parts are the release update check, doctor redaction, deploy input gates, name and text validation, the process runner, `share` and the QR writer. Some of their non-obvious choices were recorded only as source comments. The comment ban removed those comments. This record keeps the decisions that no other document holds. It continues [ADR 0032](0032-unit-test-transport-and-recovery-decisions.md). Decisions that already exist in [the vpnd notes](../../vpnd/CLAUDE.md), [the tests design notes](../../tests/DESIGN-NOTES.md), [ADR 0016](0016-egress-watchdog-and-operator-surface-decisions.md), [ADR 0025](0025-operator-script-decisions.md), [the watchdog notes](../../ansible/roles/watchdog/CLAUDE.md) or [the vpnd command reference](../reference/vpnd-commands.md) are not repeated here.

## Decision

### Release update check

#### The release fetch has one total deadline

`_fetch_network` computes one absolute deadline from `request_timeout`. Connect is bounded by `CONNECT_TIMEOUT`; once the request is sent, a daemon `threading.Timer` shuts the socket down with `SHUT_RDWR` when the deadline expires, and the body loop sets the remaining time before each read. A socket timeout alone resets after each successful read, so a peer that sends one byte at a time could keep the advisory check open without limit. The timer ignores `OSError` from the shutdown, because a completed request can close the socket before the timer fires.

The slow-header fixture proves that the check as a whole has a total deadline. It calls `fetch_latest_tag_with_timeout` with a 1 s budget and sends the status line and 100 filler header bytes one byte at a time with a 0.05 s pause, which takes about 5 s. Every byte arrives inside any per-read timeout, so only a total bound raises within the 4 s assertion. The send loop ignores `OSError`, because the worker is killed after its budget and `sendall` then fails on the closed connection. That failure is the expected outcome, not a fixture error.

Applies to: `vpnd/src/vpnd/commands/update.py` (`_fetch_network`), `vpnd/tests/test_update_cache.py`.

#### The fetch runs in one owned child process with a liveness pipe

The update check runs in one isolated Python child in its own session. The parent kills the child's process group on timeout. The child reads a parent-liveness pipe and kills its own group when that pipe closes. In-process timeouts cannot bound DNS resolution, so one owned process is the only unit that bounds resolution, connect, TLS, header and body work together. The liveness pipe ends the child when interactive dispatch is killed. The parent ignores `ProcessLookupError` from `killpg`, because the worker can exit between the return-code check and the group kill.

The signal test waits until the loopback listener receives the update request, then sends `SIGTERM` to the foreground parent only, not to the group. The received request proves that the worker was alive. The connection close that follows proves that the parent tore the worker down itself rather than through group signal delivery.

Applies to: `vpnd/src/vpnd/commands/update.py` (`fetch_latest_tag_with_timeout`, `_FETCH_WORKER`), `vpnd/tests/test_update_cache.py`.

#### The launcher test runs the real launcher path

The source-launcher update test runs `scripts/vpnd-cli.py` through `runpy` with `--root` and `update`. It replaces only `update.GITHUB_API_URL` with a loopback endpoint and substitutes no handler. A patched handler or a bypassed launcher would hide regressions in launcher bootstrap, dispatch and the real network path. Only the remote endpoint is an external boundary that a test may fake.

Applies to: `vpnd/tests/test_update_cache.py`, `scripts/vpnd-cli.py`.

### Doctor redaction

#### Share links are redacted whole

Any `vless`, `hysteria2`, `naive+https`, `amneziawg`, `ripdpi` or `sing-box` URI is redacted in full, up to whitespace, a quote or an angle bracket. Share links carry a client identifier, a REALITY public key and shortId, a password or a URL-encoded subscription URL. An `amneziawg://` link carries a whole client configuration.

Applies to: `vpnd/src/vpnd/commands/doctor.py` (`SECRET_VALUES`).

#### 43-character key values need mixed case and spare SSH fingerprints

Two value patterns redact 32-byte keys: padded base64 (43 characters plus `=`, such as AmneziaWG private and public keys) and unpadded base64url (43 characters, such as `xray.reality_private_key` from `xray x25519` and subscription tokens from `secrets.token_urlsafe(32)`). Both match only when the value holds an upper-case and a lower-case letter and is not preceded by `SHA256:`. 32 random bytes almost always hold both cases, while long identifiers rarely do. An SSH host key fingerprint is diagnostic evidence and must stay readable.

Applies to: `vpnd/src/vpnd/commands/doctor.py` (`SECRET_VALUES`).

#### Secrets path spellings are bounded

`path_pattern` adds the secrets file's directory as a spelling only when the directory is absolute, because a relative directory such as `run` would match ordinary words. It skips a path that is empty or only slashes, both before and after `realpath`: `os.path.realpath('')` is the working directory and `/` would match every path. Each spelling ends with a negative lookahead for `[0-9A-Za-z_-]`, so `/run/user/1000` does not match `/run/user/10001`.

Applies to: `vpnd/src/vpnd/commands/doctor.py` (`path_pattern`), `vpnd/tests/test_doctor_bundle.py`.

#### Resolved-path removal runs first and takes the whole line

When the resolved secrets path matches, `redact_secrets` replaces the whole LF-delimited line, including a CR before the LF. The fallback scan for `/tmp/vpn-*.secrets.yaml` runs after it and keeps the CRLF ending. This order matches the original algorithm, and the property test pins it.

Applies to: `vpnd/src/vpnd/commands/doctor.py` (`redact_secrets`), `vpnd/tests/test_proptest_redact.py`.

#### Redaction runs on the whole capture

The lifecycle fixture splits a client identifier across two pipe writes (`SPLIT_SECRET`). Redaction must run on the complete captured output, not on each pipe read, or a split value leaks.

Applies to: `vpnd/tests/test_deploy_lifecycle.py`, `vpnd/src/vpnd/commands/doctor.py`.

#### Generated share-link payloads exclude the test secrets paths

The share-link strategy filters out payloads that contain `/tmp/vpn-` or `/nonexistent`. Such a payload is redacted as a path rather than as a value, and the property would fail without a real defect.

Applies to: `vpnd/tests/test_proptest_redact.py`.

#### The doctor mutation fixture isolates HOME

The fixture points `HOME` and `XDG_CONFIG_HOME` into the test directory. A mutated host guard must still resolve registry paths inside the fixture and never reach the operator's real registry.

Applies to: `vpnd/tests/test_doctor_mutation_coverage.py`.

### Mutation testing

#### Equivalent mutants are excluded, and real ones have a killing case

These lines carry `pragma: no mutate` because their mutants are equivalent, only crash, or are already pinned by an explicit case:

- `offset = 0` in `redact_secrets`: a `None` offset makes `search(text, None)` raise `TypeError` rather than scan from 1, and a scan from 1 is pinned by the index-0 case below.
- `if line_end < 0` in `redact_secrets`: `line_end` is either -1 or at least `end`, which is greater than 0, so `< 0`, `<= 0` and `< 1` are equivalent.
- `ET.tostring(svg, encoding="utf-8")` in `write_svg`: the SVG is pure ASCII, so every ElementTree encoding spelling emits the same bytes.

Non-equivalent scan changes keep explicit cases in `test_redact_secrets_exact_output`: one case puts the path at index 0 to kill a scan that starts at offset 1, and one uses `secrets file`, a substring of the marker, to catch a scan that matches again inside the inserted marker and loops.

Applies to: `vpnd/src/vpnd/commands/doctor.py`, `vpnd/src/vpnd/pages/qr.py`, `vpnd/tests/test_doctor_mutation_coverage.py`.

### Deploy inputs and validation

#### Controller input presence never reads as a path error

`require_deploy_inputs` checks the controller mapping files with `os.path.isfile`. An unreadable or malformed path, for example an overlong name, then reads as absent. `pathlib` would raise an `OSError` whose message carries the private path to stderr. The test refuses a 300-character name and asserts that the path is not printed.

Applies to: `vpnd/src/vpnd/commands/__init__.py` (`require_deploy_inputs`), `vpnd/tests/test_deploy_lifecycle.py` (`test_missing_controller_input_refuses_before_the_first_step`).

#### `check-prereqs` runs as a bare Make goal

`deploy` calls `check-prereqs` through `runner.make.goal` with no command-line variables. The Makefile refuses any command-line variable for that goal, so the usual `ENV` and `PROVIDER` variables would fail the step. The lifecycle test asserts that the rendered command ends with `&& make check-prereqs)`.

Applies to: `vpnd/src/vpnd/commands/deploy.py` (`BARE_GOALS`), `Makefile`, `vpnd/tests/test_deploy_lifecycle.py`.

#### Provider and environment are validated as plain names

`--provider` must be one of `upcloud`, `hetzner`, `vultr` and `scaleway`. `--env` must match `[A-Za-z0-9][A-Za-z0-9-]{0,63}`. Both values become path components. A directory-existence check alone admits `..`, because `terraform/providers/..` exists, and a leading dash could be read as a flag. The test rejects `--provider ..` and passes values in the `--opt=VALUE` form, which reaches `Context.discover` even for a leading dash that argparse would otherwise take as a flag.

Applies to: `vpnd/src/vpnd/config.py` (`Context.discover`), `vpnd/tests/test_config.py`.

#### Whitespace trimming uses the Unicode White_Space set

`trim_whitespace` strips an explicit Unicode White_Space set instead of calling `str.strip()`. The default strip also removes U+001C to U+001F. Those control separators are not Unicode White_Space and must stay visible to validation.

Applies to: `vpnd/src/vpnd/text.py`.

### Compatibility with the former native implementation

#### Probe-matrix durations stay below 2\*\*63 seconds

`parse_duration` accepts only `0 < seconds < 2**63`. The bound keeps the representability limit of the former native implementation, which used a signed monotonic instant, so accepted configurations stay identical across implementations.

Applies to: `vpnd/src/vpnd/commands/probe_matrix.py` (`parse_duration`).

#### Share URL encoding escapes every non-alphanumeric byte

`urlencode` percent-encodes every UTF-8 byte outside `[0-9A-Za-z]` with upper-case hex. This matches the non-alphanumeric set of the former native implementation, including punctuation that `urllib.parse.quote` keeps, so deep links stay byte-identical.

Applies to: `vpnd/src/vpnd/commands/share.py` (`urlencode`).

#### Captured output keeps the former line semantics and every ASCII byte

Captured child output is decoded as UTF-8 with `replace`, split on LF, has a CR removed only immediately before an LF, and gets one LF per line, an unterminated tail included. These are the line semantics of the former native runner, so redaction and snapshots keep byte-identical output. Replacement keeps the output instead of failing. An ASCII byte is never part of a replaced sequence, so redaction still sees every ASCII secret value unchanged.

Applies to: `vpnd/src/vpnd/runner/process.py` (`_execute`).

### Process runner

#### Cancellation is serialised with spawn

On cancellation the runner sets the stop event while it holds `spawn_lock`. The worker holds the same lock for its final stop check and `Popen`. A delayed worker therefore cannot start a child after the cancellation is recorded.

Applies to: `vpnd/src/vpnd/runner/process.py`.

#### Each capture runs on its own worker thread

`_execute` starts a dedicated `vpnd-capture` thread for every capture instead of submitting the worker to the event loop's default executor. The shared executor has a bounded pool: it could queue probe-matrix cells, which changes how many run at the same time in a sweep, and it could start a queued job after its caller had already cancelled it.

Applies to: `vpnd/src/vpnd/runner/process.py` (`_execute`).

#### Cancellation tests are not vacuous and bound latency

After the second cancel, the repeated-cancellation test awaits a future that `loop.call_soon` resolves before it asserts that cleanup has not run. The `call_soon` order guarantees that the cancellation callback ran first. The latency test requires a silent child's cancellation to return in under 0.6 s. The worker polls `select` and `wait` every 50 ms; a 1 s interval would delay cancellation by about 1 s, and the threshold catches that.

Applies to: `vpnd/tests/test_runner.py`, `vpnd/src/vpnd/runner/process.py`.

### Share and QR output

#### Share changes the mode only of a directory it creates

`share` sets its output directory to `0700` only when it creates the directory. An existing `--out` keeps its mode, because it can be a checkout or a home directory. Bundle files are `0600` in both cases.

Applies to: `vpnd/src/vpnd/commands/share.py`.

#### QR SVGs depend on pinned library defaults

`write_svg` uses the `qrcode.QRCode()` defaults: error correction M, a 4-module quiet zone and the smallest version that fits, with byte mode (`optimize=0`). `vpnd/tests/test_qr_encode.py` compares the output with an oracle that sets these values as literals, so a changed library default fails the test. The test payloads include letters with a 40-digit numeric run, which encodes differently when mode optimisation is on, and a long subscription URL that forces a matrix above 32 modules, so the 8x scaling above the 256-pixel floor runs.

Applies to: `vpnd/src/vpnd/pages/qr.py`, `vpnd/tests/test_qr_encode.py`.

### vpnd test fixtures

#### PTY fixtures drain until exit and read EIO as EOF

The interactive fixture keeps reading the PTY master after it answers, until the child exits; a full terminal buffer would block the child and hang the test. `OSError` with `errno.EIO` from the master is EOF, because a closed PTY slave reports EOF as EIO on Linux. The prompt-signal test gives the child a separate open of the PTY slave for stderr; on Darwin, writes through the stdin descriptor would change the inherited stdin flags that the test asserts stay unchanged.

Applies to: `vpnd/tests/test_deploy_lifecycle.py`.

#### The fd chmod failure uses a procfs file supplied through Context

On Linux the test sets `secrets_file` to `/proc/self/cmdline` with `replace(fake_ctx(...), secrets_file=...)`. On Darwin it uses `chflags uchg`. procfs gives a real owner-owned regular-file descriptor that rejects `chmod`. A symlink into the fixture would be refused by the symlink check before the `chmod` path runs.

Applies to: `vpnd/tests/test_deploy_lifecycle.py`.

#### The registry lock test uses a timed barrier

Each writer waits on a two-party barrier with a timeout before it saves, and ignores `BrokenBarrierError`. Without the lock, both writers pass the barrier with stale loads and one update is lost. With the lock, one writer waits alone until the timeout breaks the barrier, the other then finds it broken, and both save in sequence.

Applies to: `vpnd/tests/test_registry.py` (`test_concurrent_host_adds_keep_both_records`).

#### The concurrent harden race ignores refused symlink generations

The racing thread swaps the path between regular files and symlinks on purpose, so `harden()` and `Secrets.load` refuse the symlink generations with `ValueError`. The test ignores those refusals, because they are the security property working. It asserts that some reads succeed, that no accepted read followed the redirect (`redirected == 0`) and that the symlink target keeps mode `0644`. A failure on `ValueError` would fail nondeterministically on correct behaviour.

Applies to: `vpnd/tests/test_secrets.py`.

### Unit tests in `tests/unit/`

#### The WARP key refresh fixture defeats a conditional GET

The fixture sets the upstream key's modification time to 1600000000 and leaves the installed keyring newer. A conditional request alone then gets HTTP 304 and never refreshes. The test therefore proves that the task replaces a mismatched key in every case.

Applies to: `tests/unit/test_warp_pin_contract.py`, `ansible/roles/warp-outbound/tasks/prepare.yml`.

#### A bulk canary needs a successful curl exit

The watchdog's bulk canary fails when `curl` exits non-zero, even when the status and both byte counts match the expected values. The test injects exit code 92 with 131072 bytes in each direction and requires a failed round trip. A transfer that `curl` reports as failed, such as an HTTP/2 stream error after the body, is not delivery.

Applies to: `tests/unit/test_watchdog_protocol_probe.py` (`test_bulk_canary_curl_failure_fails_even_with_full_byte_counts`), `ansible/roles/watchdog/templates/vpn-watchdog.sh.j2`.

#### The multi-cohort budget fixture omits the bulk canary

`_multi_cohort_vars` removes `watchdog_secrets.reality_probe_bulk_url` before rendering. The timeout budget literals in the multi-cohort tests count one zero-body canary per probe. The bulk canary adds its own request per probe and has its own test.

Applies to: `tests/unit/test_watchdog_templates.py`.

#### The 403 detector test runs a resolved Bash

The test runs `shutil.which("bash")` while it sets `PATH` to `/usr/bin:/bin`. The detector needs Bash 4 associative arrays, and with the reduced `PATH` a macOS host would select `/bin/bash` 3.2.

Applies to: `tests/unit/test_watchdog_templates.py` (`_run_nginx_403_detector`).

#### The deadline test blocks Git itself on a FIFO

The test makes `.git/info/attributes` a FIFO, so Git itself blocks when it reads attributes. With Git as the blocked process, no shell or descendant holds inherited output descriptors that could keep the pipes open and hide the timeout.

Applies to: `tests/unit/test_workspace_status.py`, `scripts/workspace-status.py`.

#### The native measurement waits for the SOCKS listener

`measurement()` polls `ss` for the client listener, with a 5 s deadline, before it runs `measure.py`. The systemd start acknowledgement comes before the SOCKS bind. Waiting keeps admission outside the measured transfer, so no authenticated request is retried or discarded.

Applies to: `tests/unit/test_xhttp_endpoint_contract_native.py`.

#### Native comparison output carries aggregates only

The native comparison tests print only technical aggregates: mode, connection count, throughput, latency and resources. They never print outbound profiles or credentials. Test logs leave the runner, and client profiles contain per-device credentials.

Applies to: `tests/unit/test_xhttp_endpoint_contract_native.py`.

#### The log task error-path test uses `/` as the log path

The test sets `xray_log_path` to `/` to drive the real log helper into its failure path. The helper refuses `/` before any mutation. The test thus exercises argument parsing and the command error path without root and without weakening the ancestor-ownership checks on the local host.

Applies to: `tests/unit/test_xray_log_task_contract.py`, `ansible/roles/xray/files/xray_log_setup.py`.

#### Geodata stays enabled on XHTTP-only nodes

`geodata_role_enabled` holds on every node where `xray_role_enabled` holds: REALITY or XHTTP enabled and the node not subscription-only. It also requires `vpn.enable_geodata` and also covers cascade ingress. The test renders both conditions for the REALITY, XHTTP and subscription-only combinations. Xray reads its geodata directory on XHTTP-only nodes too, so retiring geodata there would break Xray startup.

Applies to: `ansible/playbooks/site.yml`, `tests/unit/test_xray_xhttp_only.py`.

#### The rollback fixture pre-provisions the validation helper

The fixture installs `vpn-xray-validate` before the play and then lets the real role reconcile it. Check-mode rollback runs only on a host that is already deployed, where the helper exists, and check mode cannot install it.

Applies to: `tests/unit/test_xray_xhttp_only.py`, `ansible/roles/xray/tasks/validation-helper.yml`.

## Consequences

A change to this code must keep these properties:

- The update check stays bounded by one total deadline across resolution, connect, TLS, header and body, and its worker dies with the parent.
- Doctor redaction covers whole share links, mixed-case 43-character keys and every bounded spelling of the secrets path, runs on the complete capture, and leaves SSH fingerprints, short relative words and other users' paths readable.
- Controller input checks never print a private path, and `check-prereqs` stays a bare goal.
- Provider and environment names stay plain names, and trimming keeps control separators visible.
- Durations, share URL encoding and captured line splitting stay byte-compatible with the former native implementation.
- Cancellation never starts a child after it is recorded, and its latency stays below the tested bound. Each capture keeps its own worker thread.
- The watchdog bulk canary passes only on a successful `curl` exit.
- `share` never changes the mode of a directory it did not create.
- Tests keep their fixtures real at every internal boundary and fake only external ones.

If these are ignored, the results include: an update check that hangs dispatch, secret values or private paths in exported diagnostics, a deploy that fails at its first step, a path that escapes its root, deep links or snapshots that change bytes, an orphaned child after cancellation, a changed mode on a checkout or home directory, and tests that pass vacuously or fail on correct behaviour.

## Alternatives considered

- A per-read socket timeout for the release fetch: rejected, because it resets after each read and a trickling peer can extend the check without limit.
- In-process timeouts for the update check: rejected, because they cannot bound DNS resolution.
- `pathlib` for the controller input check: rejected, because its `OSError` text carries the private path.
- A directory-existence check for `--provider`: rejected, because `terraform/providers/..` exists.
- `str.strip()` for trimming: rejected, because it also removes U+001C to U+001F.
- The event loop's default executor for captures: rejected, because it can queue probe-matrix cells and start a queued job after its caller cancelled it.
- `urllib.parse.quote` for share URLs: rejected, because it keeps punctuation that the former implementation encoded.
- A symlink to the procfs file in the chmod test: rejected, because the symlink check refuses it before the `chmod` path.

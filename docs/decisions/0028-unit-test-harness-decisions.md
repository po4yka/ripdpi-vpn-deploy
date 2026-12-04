# 0028 — Unit test harness decisions

> **Status:** Current · **Type:** decision · **Tier:** —

Status: Accepted — 2026-12-04

## Context

This record covers the pytest suites in `tests/unit/`. These tests run the operator scripts, the Ansible task files, the workflow files and the native Linux labs. Some of their non-obvious choices were recorded only as source comments. The comment ban removed those comments. This record keeps the decisions that no other document holds. Decisions that already exist in [the tests design notes](../../tests/DESIGN-NOTES.md), [the tests folder notes](../../tests/CLAUDE.md), [the Ansible notes](../../ansible/CLAUDE.md), [the scripts notes](../../scripts/CLAUDE.md), [the CI real deploy how-to](../how-to/ci-real-deploy.md), [the deploy runbook](../how-to/deploy.md), [the restore runbook](../how-to/restore.md), [the secrets reference](../reference/secrets.md) or [ADR 0007](0007-hoster-diverse-fallback-placement.md) are not repeated here.

## Decision

### Portable tests and native lanes

#### Portable tests model privileged authority; native lanes prove it

A portable test can replace a privileged boundary with an owned model. It does this only when a native lane exercises the real boundary without mocks. A portable test does not claim the runtime behaviour of the model it uses.

- The journal authority test replaces the root-ancestor safety check (`module.safe`) with an owned-tree check. Root ancestry cannot be tested without privileges. The native publication test covers real root ancestor authority.
- The AWG retirement fixture writes its synthetic membership record through the same private ownership contract (root-owned, mode 0600 JSON) instead of running runtime acquisition. This tests retirement independently of acquisition. Consumer activation has its own native lane.
- The corrected-build receipt tests copy the Python interpreter as `amneziawg-go`. The copy exercises content and receipt identity only. It never runs as AWG, and the `synthetic-no-tun` profile cannot qualify native TUN. A receipt-admission test is not evidence of AWG runtime behaviour.

Applies to: `tests/unit/test_activation_journal_authority.py`, `tests/unit/test_amneziawg_native_lifecycle.py`, `tests/unit/test_awg_corrected_native_build.py`.

#### Fail-closed path checks get private test directories outside `/tmp`

Tests of helpers that refuse a writable system temporary ancestor create their tree in a private mode 0700 directory elsewhere. The AWG receipt regression uses `.cache/awg-source-candidate` in the checkout. The bootstrap SSH helper tests use a temporary directory in `HOME`. The production helpers fail closed on writable ancestors such as `/tmp`. On Linux the pytest temporary root is below `/tmp`, so a test there fails for a platform reason and not for the behaviour under test.

Applies to: `tests/unit/test_awg_source_correction.py`, `tests/unit/test_cloud_init_marker.py` (`ssh_config`).

#### The SSH fixture sets the `sshd_config.d` group to the effective GID

The fixture calls `os.chown` with `os.getegid()` on the fragment directory. On BSD-derived systems a new file takes the group of its parent directory. That group can differ from the process EGID and trip the helper's ownership checks.

Applies to: `tests/unit/test_cloud_init_marker.py`.

#### A forked test child always ends with `os._exit`

The forked child exits with `os._exit` and never returns: 92 when the helper raises (a pre-boundary refusal), 91 when it returns. A child that returns into pytest runs the rest of the suite a second time.

Applies to: `tests/unit/test_cloud_init_marker.py`.

#### Clock-relative fixtures are computed from the real clock at the right time

The orphan sweep fixture ages (5 hours old, 30 minutes fresh) derive from `datetime.now` at import, because `scripts/ci-orphan-sweep.py` reads the real clock. A fixed date drifts across the minimum-age boundary. The console bootstrap lease `expires_at` (now plus 1200 seconds) is computed in the test body, not at collection or in a parametrization. Collection can run more than five minutes before the test, which moves a collection-time value across the lease limit.

Applies to: `tests/unit/test_ci_orphan_sweep.py`, `tests/unit/test_console_bootstrap.py`.

#### Cleanup kills the owned process group before it reaps the leader

Cleanup does not poll or reap the session leader before `os.killpg` on its group. It sends TERM, then KILL after a 2 second `communicate` timeout, then calls `communicate` to drain and reap. Until the leader is reaped, its PID (the group ID) stays reserved. Reaping first lets the PID be reused, so `killpg` can hit an unrelated group while descendants survive.

Applies to: `tests/unit/test_client_registry.py`.

#### Stub directories come before linked tools on `PATH`

The test orders `PATH` as the temporary `bin`, then `tests/stubs/bin`, then the link directory. The link directory holds symlinks to every command on the original `PATH`, the stubs included. A stub such as `sops` finds the repository and its fixtures from `dirname "$0"`. Started through a symlink in the link directory, it would resolve that path from the wrong folder and not find them.

Applies to: `tests/unit/test_client_registry.py`.

#### The shared ingest fixture is re-exported by module-level name

The module assigns `ingest = test_field_report_ingest.ingest`. pytest resolves fixtures from the namespace of the requesting module. Removing the name that looks unused makes every test that requests `ingest` fail with "fixture not found".

Applies to: `tests/unit/test_bundle_v3_generation.py`.

#### Test plays and SOPS runners follow the real precedence and binding

The backup integrity test loads the backup role defaults as play vars but removes the `backup` key. In the real role, defaults rank below every other variable source, so the `backup` mapping comes from the secrets input. Play vars rank above role defaults, so the test removes the key and the mapping comes only from the secrets input (`vars_files` in the baseline play, the production `include_vars` loader in the isolated play), as in the real role.

The client drift tests inject a failing SOPS runner by wrapping `issuer.operate` with `runner=`, in addition to patching `encrypted.run_sops`. `operate` binds its default runner when the function is defined, so a later patch of `run_sops` does not reach it.

Applies to: `tests/unit/test_backup_integrity_contract.py`, `tests/unit/test_client_drift.py`.

#### Fault fixtures model only reachable states

A rotation of `client_delivery_identity.key` always also changes its `generation`, and the key-fault fixture changes both. Drift detection uses the generation to tell rotated authority apart. A fixture that changes only the key tests a state that cannot occur.

Applies to: `tests/unit/test_client_drift.py`.

#### Credential-generation assertions carry fixed messages

Assertions on `scripts/ci-bootstrap-secrets.sh` and `scripts/validate-secrets.py` output use fixed messages. They never include subprocess output or generated values. Assertion messages go into CI logs, so generated credentials or private diagnostics there would leak.

Applies to: `tests/unit/test_ci_real_deploy.py`.

### Cross-repository contracts

#### The node address check signed bytes are a literal

The test asserts the exact canonical byte string of the golden node address check. It does not derive the bytes from the implementation. The producer in the client repository signs exactly these bytes, so the literal is the cross-repository canonicalization pin. Do not regenerate it from `gate.signed_bytes`.

Applies to: `tests/unit/test_address_admission.py`.

#### ASN records match the address value and accept only ASCII digits

ASN record lookup compares parsed address values and accepts only ASCII decimal ASNs. It ignores lines that are not records, such as Make output. `probe-asn` prints the address as the operator typed it, so the spelling can differ from the canonical form. Unicode digit strings pass `str.isdigit` but are not ASNs.

Applies to: `tests/unit/test_address_admission.py`.

#### Negative bundle fixtures are the strict half of the contract

Every `contract/negative/neg-*.json` fixture must be rejected by `scripts/validate-bundle.py`. The client repository vendors the same files and asserts that its lenient parser reads each one without an exception. The two assertions keep producer strictness and consumer robustness aligned, so relaxing a fixture here breaks the client contract test. The fixtures run through the validator and not through the JSON Schema alone. The schema accepts a well-formed but wrong `cohort_fingerprint`; only the validator's fingerprint check rejects it.

Applies to: `tests/unit/test_bundle_schema.py`.

#### A field report ASN must be a JSON integer literal

The field report validator rejects an integral float such as `64500.0` for `network.asn`. JSON Schema Draft 2020-12 counts `64500.0` as an integer, so the schema alone admits it. The contract admits only a JSON integer literal.

Applies to: `tests/unit/test_bundle_schema.py`, `contract/negative/report-asn-float.json`.

### Agent instruction citations

#### Cited paths resolve against the Git index and a fixed search order

A path cited in `AGENTS.md`, a `CLAUDE.md`, a skill or a `DESIGN-NOTES.md` must exist in the Git index as a tracked file or directory. A path that the repository deliberately ignores, such as operator-local runtime state, is accepted. An untracked local file would otherwise hide a stale reference that fails in a clean checkout.

- A `./` or `../` citation is valid when it resolves from the note's folder or from the repository root. Commands such as `./taskctl` run from the checkout root whichever note cites them.
- An unanchored citation that looks like a file name is checked against the note folder, each parent folder and the folder's `src/`. When it resolves nowhere it is stale. Notes cite sibling roles, `ansible/group_vars` or a crate's `src/` by short name; this catches a misspelled first directory. Unanchored text that is not a file name (MIME types, CIDRs, `owner/repo`) is not checked.

Applies to: `tests/unit/test_agent_instructions.py`.

### AmneziaWG native labs

#### Lab deny lists remove the ranges that stand in for the public internet

The labs model the public internet with the ULA prefix `fd88::/64` and the benchmarking range `198.18.0.0/15`. Production denies both. `LAB_AWG_DESTINATION_DENY_V6` is the production `IPV6_DENY` without `fc00::/7`, and `LAB_AWG_DESTINATION_DENY_V4` is the production `IPV4_DENY` without `198.18.0.0/15`. The lab firewall renders with uplink `up0` and these two lists.

Applies to: `tests/unit/test_awg_dualstack_native.py`, `tests/unit/test_awg_activation_native.py`.

#### Lab clients keep native fallback routes

Each dual-stack lab client has native default routes with metric 200 in addition to the tunnel routes. Without a fallback route, a missing tunnel fails trivially. The fallback proves that the kill switch blocks traffic after a tunnel failure.

Applies to: `tests/unit/test_awg_dualstack_native.py`.

#### The activation test re-adds client default routes after it replaces addresses

After it replaces the client interface addresses, the test replaces both default routes on the interface. When an interface loses its final address, Linux can discard its routes.

Applies to: `tests/unit/test_awg_activation_native.py`.

#### Each run uses unique interface names

Each run renames the AWG instances to names built from a random token. AWG IPC sockets are keyed by interface name. Unique names stop a fixture from adopting a daemon that another run owns.

Applies to: `tests/unit/test_awg_device_binding_native.py`.

#### AWG evidence keeps only numeric columns

Evidence from `awg show` drops the first column and keeps only rows that are all decimal. The first column is a peer public key, and evidence must not carry key material.

Applies to: `tests/unit/test_awg_dualstack_native.py`.

#### The retained UDP probe binds the admitted source address

The retained UDP probe binds the client's admitted address explicitly. Earlier spoof tests add alias addresses, and IPv6 source selection could otherwise choose a spoof alias.

Applies to: `tests/unit/test_awg_dualstack_native.py`.

#### The revocation check reuses established UDP sockets

The revocation check keeps the retained UDP probe processes, their sockets and their established conntrack tuples open across claim removal and key revocation, and probes through them after each step. A fresh socket starts new conntrack state, so it cannot prove that established state stops forwarding after revocation.

Applies to: `tests/unit/test_awg_dualstack_native.py`.

#### The `awg-uplink` task works without firewall role defaults

The test runs `ansible/roles/firewall/tasks/awg-uplink.yml` with only the variables that the caller gives. The amneziawg role imports this task without the firewall role's defaults.

Applies to: `tests/unit/test_awg_dualstack.py`.

#### Molecule AWG sources carry a fixture label

The Molecule converge labels its synthetic AWG sources `molecule-fixture-v1` and uses the resolved commit heads of the local fixtures. The real role verifies resolved commits. An upstream release pin on synthetic inputs would make a fixture build look like an upstream release.

Applies to: `tests/unit/test_amneziawg_source_pins.py`.

### Operator scripts and roles

#### The audit report validator accepts repeated technical keys

`validate_report` accepts repeated technical finding keys such as `uncommon_network_protocol_enabled` and keeps the strict receipt. The supported Lynis 3.0.9 producer repeats this key in its report.

Applies to: `tests/unit/test_audit_improvement_host_contracts.py`.

#### The offline drift test runs only the read and compare tasks

The offline drift test runs only the read and compare tasks of `ansible/roles/xray/tasks/drift.yml`. Version and service probes need a real guest, and other tests cover them.

Applies to: `tests/unit/test_audit_operator_paths.py`.

#### Blue-green test input follows the prompt order

The scripted answers are, in order: plan review, SSH pin, SSH ownership, dry-run review and traffic swing. `scripts/blue-green.sh` reads its confirmations in sequence. A new or reordered prompt in the script needs the same change in this input.

Applies to: `tests/unit/test_audit_operator_paths.py`.

#### Blue-green removes its plaintext secrets on SIGTERM

`scripts/blue-green.sh` traps TERM with `exit 143`, so the EXIT trap `cleanup_secrets` runs and removes the decrypted secrets files and their temporary directory. The EXIT trap alone is not enough. Fleet rotation stops blue-green with SIGTERM, and bash does not run an EXIT trap when an untrapped SIGTERM kills it. Decrypted secrets would then stay on disk.

Applies to: `tests/unit/test_blue_green_lifecycle.py`, `scripts/blue-green.sh`.

#### The restore drill test rewrites only the baseline paths

The test rewrites only the fixed baseline paths (the restic password file and the `etc/` arguments of `require_file` and `require_nonempty_directory`) into the sandbox. It leaves the rendered Xray authoritative selector unchanged, so its real JSON validation runs. restic keeps absolute snapshot input paths, so restored paths sit below the sandbox hierarchy.

Applies to: `tests/unit/test_backup_profile_inputs.py`.

#### The restore drill can write only the repository and `/var/backups`

The restore drill service gets `ReadWritePaths` for the restic repository directory and `/var/backups`, and no other writable path. restic takes a lock inside the repository that it reads, so even a read-only drill needs a writable repository directory. Any other writable path widens the drill sandbox.

Applies to: `tests/unit/test_backup_restore_drill_contract.py`.

#### `vpn-baseline-sysctl` is the only kernel application boundary

Forwarding changes apply through the ordered helper `/usr/local/libexec/vpn-baseline-sysctl`. It stays the final baseline task and the only place that applies kernel settings. A second direct `sysctl` call in the forwarding tasks would bypass that order.

Applies to: `tests/unit/test_baseline_forwarding_transaction.py`.

#### A production bootstrap selection has no cleanup fence

An egress-proxy router selection and a payload-origin selection each have exactly four fences (configuration, inventory, key and pin) and no cleanup fence. Cleanup fences authorize teardown and belong only to disposable environments. A production node must never be selected with one.

Applies to: `tests/unit/test_bootstrap_tailnet.py`.

#### Real-Ansible tests make SSH and sudo raise

Tests that run real `ansible-playbook` replace the SSH `Connection._run` and the sudo `BecomeModule.build_become_command` with a function that raises. An accidental SSH connection or privilege escalation then fails before any network or privilege operation. A mock that returns success would let a local-delegation regression pass.

Applies to: `tests/unit/test_bootstrap_tailnet.py`, `tests/unit/test_deploy_controller.py`.

#### The cascade relay applies backpressure and keeps its idle deadline

The relay uses finite buffers, so a peer that stops reading applies backpressure. A writer that is blocked on that peer still honours `idle_seconds` and ends. Unbounded buffering lets a peer that does not read exhaust memory (the test sends 8 MiB). A blocked write without a deadline holds the relay thread forever.

Applies to: `tests/unit/test_cascade_classifier_proxy.py`.

#### The CDN sandbox test owns its read-only nginx binding

The native sandbox test creates its own `shared-nginx` tree below the unit's `/var/lib` base for the read-only binding. A binding that the fixture owns makes the original chown failure reproducible whatever worker identity another test uses.

Applies to: `tests/unit/test_cdn_candidate_sandbox_native.py`.

#### `check-certs.sh` never prompts and tolerates producer SIGPIPE

The test asserts in the source that `scripts/check-certs.sh` calls `openssl pkey` with `-passin pass:`. Without a controlling terminal, a passphrase prompt fails exactly like a key mismatch, so a subprocess run cannot tell them apart. A second test sends a certificate chain larger than the pipe buffer. `openssl` closes stdin after the first certificate, and the producer gets SIGPIPE. Under `pipefail` that SIGPIPE must not turn a parsed certificate into a false mismatch.

Applies to: `tests/unit/test_check_certs_key_match.py`.

#### The listener probe reads the SSH banner as a stream

The test server sends the banner one byte per write, so `verify_listener` must accumulate reads. TCP is a byte stream. A probe that expects the banner in one segment fails at random on real hosts.

Applies to: `tests/unit/test_cloud_init_restart_acceptance.py`.

#### Mapping overrides replace the earlier mapping

A higher-precedence mapping replaces the earlier one as a whole; it is not deep-merged. This mirrors the Ansible replace hash behaviour for `group_vars`.

- Every `vpn.enable_* | default(...)` expression in the ordinary playbooks must evaluate to the `ansible/group_vars/all.yml` default when the key is absent, and must keep an explicit `true` or `false`. A cohort's `vpn` mapping replaces the `all.yml` mapping, so an omitted key reaches only the expression's own default.
- A missing `vpn.enable_hysteria` key means Hysteria is on. A cohort that must have no listener sets `enable_hysteria: false` explicitly, and the no-listener promotion gate refuses a cohort that only omits the key. Otherwise the source default converges a Hysteria listener on a host that the gate takes as egress-only.
- The bootstrap grant policy replaces the earlier `subscription` mapping, so the default lifetime of 604800 seconds applies when the override omits it. Merging would make the grant differ from the grant of the deployed host.

Applies to: `tests/unit/test_deploy_profile_guard.py`, `tests/unit/test_deploy_controller.py`, `tests/unit/test_client_registry.py`.

#### The `backup-configure` assertion stays fail-closed

The `backup-configure` playbook asserts `vpn.enable_backup | default(false)`. This is a fail-closed prerequisite, not a transport selector, so the toggle-default guard leaves it out. Do not relax its rejection of missing input to the source default. That would let a run continue without the required backup configuration.

Applies to: `tests/unit/test_deploy_profile_guard.py`, `ansible/playbooks/backup-configure.yml`.

#### The deploy controller checks the inventory environment before it reads secrets

The controller refuses an inventory and `ENV` mismatch before it reads or validates the secrets file. The test sets the secrets file to mode 0644, which the secrets read also refuses. It asserts the `ENV` error message and that `validate-secrets.py`, `ssh` and `ansible-playbook` never ran. This proves that the environment check comes first, so a wrong-environment run never touches secrets.

Applies to: `tests/unit/test_deploy_controller.py`.

#### Interrupt tests signal the whole process group

Tests that simulate Ctrl-C during a Make-driven deploy send SIGINT to the process group with `os.killpg`, not only to the Make PID. A terminal Ctrl-C delivers SIGINT to the whole foreground process group. SIGINT to the Make PID alone does not reach its recipe process as a keyboard interrupt, so the test would exercise a different path.

Applies to: `tests/unit/test_deploy_controller.py`.

### CI workflows and selection

#### The portable-test check counts modules

The live check asserts at least 100 portable modules and does not list module names. The selector builds a textual consumer graph. A module name in this file would make that module reachable through this file and change the selection under test.

Applies to: `tests/unit/test_ci_dependency_selection.py`.

#### Job-name prefixes stop at the suffix that GitHub Actions adds

Selector job-name prefixes match the workflow job name up to the suffix that GitHub Actions adds: ` (` for a matrix job with a static name, ` / ` for a reusable-workflow job, and the text before `${{` for an expression name. GitHub Actions appends the matrix values in parentheses to a matrix job with a static name, so an exact-name match never finds the reported check.

Applies to: `tests/unit/test_ci_dependency_selection.py`.

#### Native package installs stay on the dated archive snapshot

Every apt call for pinned native packages, retries included, uses the dated snapshot `20261101T120000Z` with `APT::Update::Error-Mode=any`. The live archive keeps only the newest build, so pinned versions such as nftables 1.0.9-1ubuntu0.1 and nginx 1.24.0-2ubuntu7.19 disappear from it. A fallback to the live archive would fail or drift.

Applies to: `tests/unit/test_ci_tooling_cache.py`, `.github/workflows/ci.yml`.

#### Runner apt installs refresh lists through the shared action

A workflow step that runs `apt-get` does not run `apt-get update` itself. It uses `./.github/actions/apt-update`, which limits the sources to `ubuntu.sources`, unless the step isolates its own sources with `Dir::Etc::sourceparts=-`. A third-party package source in the runner image has answered 403 and failed `apt-get update`.

Applies to: `tests/unit/test_ci_tooling_cache.py`, `.github/actions/apt-update/action.yml`.

#### `taskctl` consumer jobs check out full history

The `task-contract` and `unit-tests` jobs check out with `fetch-depth: 0`. The `workspace-status` integration follows archive receipts to their immutable source commits. A shallow checkout would bypass that proof.

Applies to: `tests/unit/test_ci_tooling_cache.py`, `.github/workflows/ci.yml`.

#### The orphan sweep never runs on pull request events

The credentialed orphan sweep workflow starts only on `schedule` and `workflow_dispatch`. The sweep holds provider credentials directly, so a pull request trigger would expose them to untrusted code. Tests that read workflow triggers index the parsed document by `True`, not `'on'`. PyYAML follows YAML 1.1 and parses the bare `on:` key as boolean `True`, so a lookup of `'on'` silently finds nothing.

Applies to: `tests/unit/test_credentialed_deploy_gate_contract.py`, `.github/workflows/ci-disposable-orphan-sweep.yml`.

#### The issue intake policy keeps update-bot issues open

The issue intake policy exempts `github-actions[bot]` and `dependabot[bot]`, so their issues are not closed automatically. Update bots report their own configuration errors, such as a broken Dependabot configuration, only by opening issues. Closing them would hide that updates have stopped.

Applies to: `tests/unit/test_dependabot_cooldown_contract.py`, `.github/workflows/issue-intake-policy.yml`.

## Consequences

A change to these tests must keep each property above. A portable model of a privileged boundary stays valid only while its native lane runs the real boundary. Literal pins of cross-repository bytes and negative fixtures change only together with the client repository. Lab deny lists stay derived from the production lists minus the two stand-in ranges. Test inputs that follow a script's prompt order, a role's precedence or a function's binding time change with that script, role or function.

If a test ignores these decisions, it passes for the wrong reason or fails for a reason that is not under test. A test that reaps a process before it kills the group, or that indexes `'on'` in a workflow, can pass while it checks nothing. A fixture under `/tmp` fails only on Linux. A regenerated signed-byte literal hides a canonicalization break in the client contract. An assertion message that carries subprocess output can put generated credentials into CI logs. A missing SIGTERM trap or a relaxed `backup-configure` assertion changes production behaviour, and the tests that pin them are the only guard.

## Alternatives considered

- Deriving the signed bytes from the implementation: rejected, because the client repository signs exactly the literal bytes and a derived value cannot detect a canonicalization change.
- Validating negative fixtures and the field report ASN with the JSON Schema alone: rejected, because the schema admits a wrong `cohort_fingerprint` and an integral float ASN.
- Running the restore drill read-only: rejected, because restic takes a lock in the repository that it reads.
- Relying on the EXIT trap alone in `scripts/blue-green.sh`: rejected, because bash does not run it when an untrapped SIGTERM kills the script.
- Naming portable modules in the selection test: rejected, because a name in the test changes the textual consumer graph under test.
- Signalling only the Make PID in interrupt tests: rejected, because it does not reproduce a terminal Ctrl-C.

The comments recorded no other alternatives.

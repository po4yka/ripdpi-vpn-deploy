# 0014 — Runtime release helper decisions

> **Status:** Current · **Type:** decision · **Tier:** CORE

Status: Accepted — 2026-12-04

## Context

This record covers the Python helpers of the `runtime-release` Ansible role in `ansible/roles/runtime-release/files/`. The role is the shared immutable runtime publication and rollback boundary for the baseline transports. It is CORE in [the tiering decision](0002-role-and-doc-tiering.md) and in `ansible/role-tiers.yml`, so this record uses the CORE tier.

The helpers are: the source-build receipt helper (`runtime_build_receipt.py`), the release activation helper (`runtime_release_activate.py`), the device revocation barrier (`device_revocation_barrier.py`), the transport runtime transaction, acceptance, validation and rollback helpers (`transport_runtime_*.py`), the unit state helper (`systemd-unit-state.py`) and the retirement validator (`validate_retirement.py`).

Before this record, the decisions below existed only as source comments. The repository comment ban removed those comments. The code that they explained remains. Decisions that [the role notes](../../ansible/roles/runtime-release/CLAUDE.md), [the Hysteria role notes](../../ansible/roles/hysteria/CLAUDE.md) or [the rollback runbook](../how-to/rollback.md) already record are not repeated here.

## Decision

### Device revocation barrier

#### Boot admission is in place before the fence stops the unit

The Snell and Naive units run `device_revocation_barrier.py admit` as an `ExecStartPre` boot admission. The role installs that unit before the `begin` action arms the durable revocation fence. `begin` then runs `systemctl daemon-reload` and stops the unit.

Reason: the `daemon-reload` must load the unit with its boot admission. A reboot after the fence then cannot start the old generation.

Applies to: `ansible/roles/runtime-release/files/device_revocation_barrier.py`.

#### An activate retry proves the loaded runtime, not only the receipt

The `activate` action returns unchanged only when the fence receipt nodes and the unit fields match. When the plan keeps the unit file, the unit must also be active and the executable of its running `MainPID` must be `/usr/local/bin/sing-box-snell` or `/usr/local/bin/caddy-naive`. Otherwise it activates again.

Reason: the acknowledgement of a successful activation can be lost. A retry must prove the loaded runtime and the exact bytes instead of trusting the receipt.

Applies to: `ansible/roles/runtime-release/files/device_revocation_barrier.py`.

### Source-build guardian

#### Guardian protocol records are one byte

Every guardian control and status record is exactly one byte. A write is successful only when `os.write` returns 1. Reads take one byte at a time.

Reason: a one-byte write is below `PIPE_BUF`, so it is atomic on a pipe. A record can never arrive split or interleaved with another record.

Applies to: `ansible/roles/runtime-release/files/runtime_build_receipt.py` (`_guardian_write`, `_guardian_read`).

#### A queued cancellation does not fail the release wait

While the guardian waits for release, it skips a `C` (cancel) record and continues to wait. Only `R` releases the guardian. EOF or the timeout fails.

Reason: a cancellation can be queued correctly before the release record of the owner arrives.

Applies to: `ansible/roles/runtime-release/files/runtime_build_receipt.py` (`_guardian_release`).

#### A failure before detach kills the still-owned group

When the guardian fails before it leaves its original process group, it sends `SIGKILL` to that group, which includes the guardian.

Reason: if the supervisor disappeared before detach, there is no external group to join. If the supervisor is alive, it keeps the guardian unreaped and reports the missing cleanup proof as a category.

Applies to: `ansible/roles/runtime-release/files/runtime_build_receipt.py` (`_guard_build_command`).

#### Build commands change directory through the retained descriptor

When `/proc/self/fd/<fd>` is a directory (Linux), a build command gets it as `cwd`. On other systems, a child-only `preexec_fn` calls `os.fchdir` on the retained directory descriptor.

Reason: macOS cannot change directory to a directory descriptor through `/dev/fd`. The fallback still changes directory through the retained descriptor and never through a pathname.

Applies to: `ansible/roles/runtime-release/files/runtime_build_receipt.py` (`_retained_cwd_options`).

#### Recovery descriptor close errors are not retried

`_close_recovery_outputs` ignores an `OSError` from closing a recovery output parent descriptor.

Reason: after `close()` fails, the descriptor state is unspecified. A retry or a report cannot restore a known state.

Applies to: `ansible/roles/runtime-release/files/runtime_build_receipt.py`.

### Release activation and storage setup

#### Helper lock waits are bounded

The host-local activation lock wait is bounded by `LOCK_TIMEOUT_SECONDS` (600 seconds) and refuses with `install-root-locked` when it expires. The source-build project lock uses the same pattern with its own bound (300 seconds) and refuses with `build-lock-timeout`.

Reason: a hung earlier run must refuse the new run. It must not block its deploy without limit.

Applies to: `ansible/roles/runtime-release/files/runtime_release_activate.py`, `ansible/roles/runtime-release/files/runtime_build_receipt.py`.

#### The shared staging root admits a racing creator

`prepare_staging` accepts `FileExistsError` when it creates the shared staging root. It then opens the directory and validates owner, group and mode.

Reason: a concurrent controller can create the shared staging root first. Validation, not creation, establishes trust.

Applies to: `ansible/roles/runtime-release/files/runtime_release_activate.py`.

#### Failed setup retains uncertain nodes

When setup fails after the helper created a staging, transaction or release directory, the helper tries only `rmdir` and unlinks of the children that it created. When a removal fails, the helper keeps the node and raises the primary setup error.

Reason: a raced, replaced or non-empty node stays for fail-closed review or recovery. The helper never deletes it recursively. The primary setup failure stays the reported cause.

Applies to: `ansible/roles/runtime-release/files/runtime_release_activate.py` (`prepare_staging`, `_owned_release_directory`).

#### Stage-only check mode predicts the same link candidates

In check mode with `stage_only`, the predicted result includes the `links` list that the apply run would select.

Reason: consumers build their complete transport plan from these candidates. Check mode must therefore predict the same selection as apply.

Applies to: `ansible/roles/runtime-release/files/runtime_release_activate.py` (`activate`).

### Transport runtime transaction

#### Validate every item before the first mutation

Pending journal recovery validates every `before` and `after` backup node and the live node before any recovery mutation. Unit state restore runs `inspect()` on every unit name before it issues a `systemctl` lifecycle command.

Reason: a foreign node or a malformed name found partway through would leave a partly recovered or partly restored state.

Applies to: `ansible/roles/runtime-release/files/transport_runtime_transaction.py` (`Transaction.journal`), `ansible/roles/runtime-release/files/systemd-unit-state.py` (`restore`).

#### Private records reject JSON null

`read_private` refuses a record whose JSON value is `null` with `record-invalid`.

Reason: only a missing inode represents an absent record. A root-owned JSON `null` could otherwise look like permission to replace unknown state.

Applies to: `ansible/roles/runtime-release/files/transport_runtime_transaction.py`.

#### Scratch nodes use unique names and have no cleanup authority

Record writes use `tempfile.mkstemp` with a `.write-<name>-` prefix before publication. Preparation creates a unique `.prepare-` directory with `tempfile.mkdtemp` and mode `0700` in the state root.

Reason: a process death can leave an uncommitted write or a scratch directory. A unique name cannot block the next record or a retry. A leftover stays private, and the helper never scans for it or deletes it without a durable claim. Only the process that created a write temporary removes it, after it confirms the inode identity.

Applies to: `ansible/roles/runtime-release/files/transport_runtime_transaction.py` (`Transaction.record`, `Transaction.prepare`).

#### Backup claims use `os.link`

The helper claims the fixed `before-<index>` and `after-<index>` backup names with `os.link`, not with rename or open.

Reason: `link()` fails when the name exists. A foreign node at a fixed name is never overwritten, even when another root caller races the claim.

Applies to: `ansible/roles/runtime-release/files/transport_runtime_transaction.py` (`Transaction.prepare`).

#### Recovery removes a leftover backup hard link

When the live inode already equals the desired node, `replace()` removes the matching saved backup link before it returns.

Reason: a process death before publication can leave the original selected inode hard-linked to its claimed backup. The strict runtime owner later refuses a unit or configuration file with more than one link.

Applies to: `ansible/roles/runtime-release/files/transport_runtime_transaction.py` (`Transaction.replace`).

#### Cleanup retires only recorded inodes

`cleanup()` iterates the journal entries only. It never scans the state root.

Reason: an unknown node in the state root has no cleanup authority. Only exact recorded inodes may be retired.

Applies to: `ansible/roles/runtime-release/files/transport_runtime_transaction.py` (`Transaction.cleanup`).

#### Unfinished revocation recovery rolls forward

When a revocation fence has no receipt, recovery stops the adapter and replaces every non-deferred entry with its `after` (candidate) node. It never restores the `before` nodes.

Reason: revocation is never rolled back. Roles can then render the same membership and configuration again without reading the temporary hard-link state of the old inode.

Applies to: `ansible/roles/runtime-release/files/transport_runtime_transaction.py` (`Transaction.recover`).

#### The revocation fence keeps retired paths absent

When the fence authority matches, `apply()` adds every path from the fence `absent` list that the caller no longer declares as an absent candidate.

Reason: a deleted membership record cannot generate the retired path names again. The persisted original plan keeps their exact absence selected.

Applies to: `ansible/roles/runtime-release/files/transport_runtime_transaction.py` (`Transaction.apply`).

### Transport runtime acceptance

#### Hysteria candidates are validated by a real startup

Xray candidates are validated with `xray run -test` against the exact staged assets. Hysteria candidates are validated by a start in an owned network namespace fixture.

Reason: Hysteria has no server configuration check flag. The helper must not use an invented flag. A real owned startup is the validation.

Applies to: `ansible/roles/runtime-release/files/transport_runtime_accept.py` (`Adapter.validate`), `ansible/roles/runtime-release/files/transport_runtime_validate.py` (`validate_hysteria`).

#### A rejected candidate stops before any inode restore

`Adapter.stop` stops each loaded owned unit. Each unit must then report `MainPID` 0 and a state other than active, or the adapter refuses with `unit-stop-unconfirmed` before it restores any inode.

Reason: a rejected candidate can be in startup or in an automatic restart. Its durable intent already binds the exact owned unit. A stop first, with a stable PID-zero state, prevents a restart that races the restore.

Applies to: `ansible/roles/runtime-release/files/transport_runtime_accept.py`.

#### Enablement links are cleared while unit files still exist

After the controller unit stops, `Adapter.stop` disables it before rollback restores files. Frontend units that the plan declares absent (retiring) and that are still loaded are also disabled during the stop. No other frontend unit is disabled.

Reason: rollback can remove a new unit file, so its enablement links must go first or a dangling boot link stays. `systemctl disable` needs the original unit file. The journal already records the prior enablement of the retiring units for restoration.

Applies to: `ansible/roles/runtime-release/files/transport_runtime_accept.py`.

#### Compensation starts the controller, not the frontends

When the recorded controller state was active, compensation starts the controller and waits for generation readiness. It starts or stops frontend units directly only when no active controller was recorded.

Reason: the controller owns normal frontend startup. A direct frontend start would bypass it.

Applies to: `ansible/roles/runtime-release/files/transport_runtime_accept.py` (`Adapter.restore`).

#### The last candidate declaration for a path wins

The helper removes duplicate candidates by path and keeps the last declaration.

Reason: one play can declare the same staged binary or asset more than once. The canonical consumer includes the frontend authority once.

Applies to: `ansible/roles/runtime-release/files/transport_runtime_accept.py` (`main`).

#### Bootstrap records parameters only on first use

`--bootstrap` records `parameters.json` only when no pending, preparation or compensating journal, no parameters and no accepted receipt exist.

Reason: first-use recovery needs private inputs before any acceptance. After the helper publishes authority, bootstrap must never write it again.

Applies to: `ansible/roles/runtime-release/files/transport_runtime_accept.py` (`main`).

#### Adoption of a legacy guarded receipt requires live proof

`--bootstrap` adopts an existing guarded-generation receipt (`/var/lib/ripdpi/transport-egress/accepted.json`) only after `adapter.ready()` proves fresh native frontend traffic and the loaded executable identity.

Reason: a stored receipt alone does not prove that the running runtime matches it.

Applies to: `ansible/roles/runtime-release/files/transport_runtime_accept.py` (`main`).

### Candidate validation

#### Validation system commands get 30 seconds

`SYSTEM_COMMAND_SECONDS = 30` bounds the `systemctl daemon-reload`, `systemctl show` and `ip` namespace commands of candidate validation and lease recovery. The candidate start uses the caller's validation timeout, and the lease recovery stop uses 10 seconds.

Reason: validation load stalls systemd and namespace tools on small hosts with slow disks. A shorter bound gave false failures.

Applies to: `ansible/roles/runtime-release/files/transport_runtime_validate.py`.

#### Validation resources get cleanup authority only from a durable lease

The validation unit, namespace and staging directory use a unique `ripdpi-candidate-<random>` token. They get cleanup authority only after the complete exact lease is recorded.

Reason: unique unclaimed preparation cannot collide with another run, and nothing unclaimed may be deleted.

Applies to: `ansible/roles/runtime-release/files/transport_runtime_validate.py` (`validate_hysteria`).

#### Lease cleanup inspects again before the first deletion

Lease cleanup records the `cleaning` phase and runs `inspect_lease` before it deletes the unit, the namespace or the directory.

Reason: after a process death during cleanup, a retry may accept only recorded absence. A replaced or added inode still refuses before the first deletion.

Applies to: `ansible/roles/runtime-release/files/transport_runtime_validate.py` (`recover_validation`).

#### The lease binds the validation unit content by SHA256

The lease records the SHA256 of the validation unit in addition to its inode identity.

Reason: the digest checks unit content independently, so a rewrite of the same inode is detected.

Applies to: `ansible/roles/runtime-release/files/transport_runtime_validate.py` (`validate_hysteria`).

#### The validation unit removes dependency lines

The validation copy of the unit removes the `After=`, `Before=`, `BindsTo=`, `Requires=`, `Wants=`, `Requisite=`, `PartOf=` and `Upholds=` lines. It keeps the sandbox directives.

Reason: an empty dependency assignment does not reset the systemd dependency graph. The lines must go, so that candidate admission does not pull the production normalizer into its owned namespace.

Applies to: `ansible/roles/runtime-release/files/transport_runtime_validate.py` (`validate_hysteria`).

### Rollback and retirement

#### Rollback identity comparison makes UUIDs canonical

`admitted_identities` normalizes each 36-character hexadecimal-and-dash identity through `uuid.UUID` before the readmission comparison. It compares other credential fields (passwords, auth values, REALITY short IDs) exactly.

Reason: Xray reads a UUID without regard to case. A UUID with changed case in an older configuration would otherwise pass the readmission check.

Applies to: `ansible/roles/runtime-release/files/transport_runtime_rollback.py`.

#### Rollback admits only releases that the runtime publisher owns

`verified_release` admits a release directory only when its runtime release receipt has the exact schema, version and binary name, and the binary has the expected owner, group, mode, single link and receipt SHA256. Otherwise it refuses with `rollback-release-unowned` or `rollback-release-changed`.

Reason: the accepted receipt claims every rollback candidate by inode and digest. A path that another publisher owns would be claimed by the wrong receipt.

Applies to: `ansible/roles/runtime-release/files/transport_runtime_rollback.py` (`verified_release`, `runtime_candidates`).

#### Rollback refusals print only the category

The rollback entry point prints a `Refusal` to standard error as `transport-rollback-refused: <category>`. It prints any other exception as `transport-rollback-refused` without detail.

Reason: a refusal category holds no private value, so the print is safe and tells the operator which rule stopped the rollback. Other exception text can hold private values.

Applies to: `ansible/roles/runtime-release/files/transport_runtime_rollback.py`.

#### Retirement keeps administrative unit masks

The retirement validator skips a declared `.service`, `.timer` or `.target` path under `/etc/systemd/system` or `/run/systemd/system` that is a symlink to `/dev/null`. It still requires that the validating user (root on managed hosts) owns that symlink.

Reason: an administrative unit mask records owner intent. It is not a runtime artifact, and it must survive retirement.

Applies to: `ansible/roles/runtime-release/files/validate_retirement.py`.

## Consequences

A change to these helpers must keep these properties:

- No refusal, cleanup or recovery path deletes a node that a durable record does not claim. Unique scratch names, retained uncertain nodes and journal-only cleanup depend on this.
- Validation of the complete input comes before the first mutation, in recovery, unit restore and lease cleanup.
- Device revocation only moves forward. Boot admission stays in place before the fence stops a unit, and a retry proves the loaded executable.
- The guarded-generation controller stays the owner of frontend startup during compensation. Enablement links are cleared while the unit files still exist.
- Check-mode predictions select the same candidates as apply.
- Operator output of rollback holds only finite categories.

If a change ignores these properties, the results include: a reboot that starts a revoked generation, a partial restore after a late refusal, deletion of a foreign inode, a dangling boot link after rollback, a rollback that gives a removed device access again, or a deploy that waits without limit on a hung lock.

## Alternatives considered

- Unbounded lock waits: rejected, because a hung earlier run would block the deploy without limit.
- A Hysteria server configuration check flag: rejected, because the server has no such flag.
- Empty dependency assignments in the validation unit: rejected, because they do not reset the systemd dependency graph.
- Rename or open for backup claims: rejected, because only `link()` fails when the fixed name exists.
- A shorter system command bound: rejected, because it gave false failures on small hosts with slow disks.

For the other decisions, the source comments recorded no alternatives.

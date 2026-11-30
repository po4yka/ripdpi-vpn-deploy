## Context

See proposal.md for the motivation. All numbers below come from the script in
Appendix B, run against the `Makefile` at `e9e905c5`. Line numbers refer to
that revision.

### Measured shape of the boundary

| Measure | Value |
|---|---|
| Lines / rule targets | 2388 / 219 |
| Conditionals that read `MAKECMDGOALS` | 86 |
| Goal-conditional blocks (not nested in another goal block) | 46, covering 83 goals |
| Blocks that apply the full pattern (literal copy, `unexport`, `MAKEOVERRIDES :=`) | 25 |
| `$(origin` references / `override X := $(value Y)` copies | 65 / 197 |
| Hand-written credential lists | 3 (7, 10 and 14 names) plus single-name checks |
| Goals handled in more than one block | 16 (for example `staging-destroy` in 4 blocks) |

Lines 3-306 are one `ifeq ... else ifneq ...` chain. Each branch serves one
group of goals and ends at its own recipes. A goal in this chain never reaches
the `-include .fleet.mk` at line 709, so operator configuration is never parsed
for it; `workspace-status` (line 3) depends on this, and the tests prove it by
replacing `.fleet.mk` with `$(error ...)`. The `else` at line 307 holds the rest
of the file: defaults, the include, eager assignments, and 25 more goal blocks
that run after the include.

### Inventory summary and inconsistencies

Appendix A has one row per goal block: the goals, the arity check, the
command-line rule, the variables that must come from the environment, the
literal copies, the unexported variables, `MAKEOVERRIDES`, the `$`/quote check
and the programs that the goals' recipes run. The script reports these
differences between blocks that apply one rule:

1. **Two origin filters.** Four blocks (3-9, 10-19, 73-82, 83-94) reject
   `$(filter command line,$(origin V))`. Thirteen blocks use
   `$(filter command line override,...)`. Make's `filter` matches words, so the
   second form also catches the `override` word of `environment override`
   (`make -e`) and of a makefile `override`; the first form does not.
2. **No command-line rule.** 12 of the 25 full-pattern blocks (recovery,
   device-lifecycle, device-migration, probe-payload-throttle, setup-yubikey,
   emit-xray, issue-hysteria-ech, awg-issue/awg-revoke, naive-*,
   install-ssh-recovery, migrate-ssh-ownership, observability operator goals)
   copy their inputs but accept any other command-line assignment, including
   `SHELL`, which Make uses as the recipe interpreter. In all, 24 blocks copy
   caller input without such a refusal.
3. **Arity.** 22 blocks use `$(words $(MAKECMDGOALS)),1`, 9 compare
   `$(MAKECMDGOALS)` with one name, 1 (1134-1143) refuses other goals but
   allows several verbs of its own set, and 14 have no arity check.
4. **Make control variables.** 25 blocks unexport `MAKEFLAGS MFLAGS`; only
   block 20-72 also unexports `MAKEFILES GNUMAKEFLAGS`.
5. **Credential lists.** Block 402-427 lists 10 provider names (UpCloud,
   Hetzner, Scaleway). Block 725-764 lists 7 (UpCloud, Vultr). Block 658-700
   lists 14 (adds `SOPS_AGE_KEY_FILE`, `SOPS_AGE_KEY_CMD`, `TAILSCALE_AUTH_KEY`,
   Hetzner, Scaleway). Blocks 446-477, 482-516 and 768-776 check
   `TAILSCALE_AUTH_KEY` alone; 554-588 checks `UPCLOUD_TOKEN` alone. No block
   applies the union.
6. **Literal-character check.** Only 521-549, 554-588, 593-653 and 658-700
   refuse `$`, `"` and `'` in their inputs.
7. **Three copy forms.** Renamed copy (`V -> V_LITERAL`, then `unexport V`),
   in-place copy (`override V := $(value V)`), and default-or-literal
   (`$(if $(filter file default undefined,$(origin V)),$(V),$(value V))`, used
   by the deploy and observability blocks so that `.fleet.mk` defaults still
   expand).
8. **Split goals.** The staging cleanup goals are handled in blocks 702-707,
   717-720, 725-764 and 1425-1429; the disposable liveness goals in 593-653,
   717-720 and 2053-2056. A reader must combine up to four blocks to know what
   one goal accepts.
9. **Renamed copy with the original still exported (confirmed defect).** The
   script lists blocks that make a renamed copy but neither unexport the
   original nor copy it in place: 1478-1482 `emit-incy` (`CLIENT OUTPUT`),
   1490-1494 `emit-incy-config` (`RECIPIENT OUTPUT`), 1940-1945 `emit-qr`
   (`CLIENT TYPE OUT`), 2187-2218 observability operator goals
   (`OBSERVABILITY_HOST OBSERVABILITY_COMPONENT OBSERVABILITY_VARS
   OBSERVABILITY_ROLLBACK_MANIFEST`) and 2351-2362 `blue-green` (`ENV`). The
   `blue-green` row is a false positive: block 717-720 copies `ENV` in place for
   that goal. The other four were reproduced (see "Measured Make behaviour").

### Threat in the repository's own words

The Makefile comments state the threat directly:

- "This goal treats caller fields as literal data, not make/shell programs."
  (line 1344)
- "Staging credentials are ambient capabilities, never Make expressions. Reject
  every non-environment origin before eager assignments or child-environment
  construction can expand attacker-controlled Make syntax." (lines 722-724)
- "Capture command-line values literally before any included make logic can
  expand them" (lines 354-355) and "Reject capability assignments before Make
  can expand exported expressions." (line 445)
- "The included fleet file remains trusted executable Make configuration."
  (line 716)

`scripts/DESIGN-NOTES.md` (checkout discovery) adds that discovery identifies
variables by origin and rejects them without expanding values, including recipe
controls such as `SHELL` and `.SHELLFLAGS` that Make itself consumes.
`vpnd/src/vpnd/runner/make.py` refuses a value because "make expands
command-line variable values inside recipe shells", and removes inherited
`MAKEFLAGS`, `MAKEFILES`, `MFLAGS` and `GNUMAKEFLAGS` because they "can inject
files, flags or parent command variables". Task `SCR-1792057680449496` lists
the hostile spellings: `$(shell ...)`, a command substitution, a quote, a
backtick.

The tests encode the same model. `tests/unit/test_recovery_make.py`,
`test_tailnet_network_make_boundary.py`, `test_disposable_liveness_make.py` and
the other `*_make.py` files copy the real `Makefile` to a temporary directory,
replace `.fleet.mk` with `$(error ...)`, pass `$(shell touch MARKER)` values,
run recording stub scripts, and assert that `MARKER` does not exist and that
the stub received the exact value. `tests/unit/test_make_strict_gates.py` and
`test_operator_verb_scope.py` cover recipe forwarding and the exact-node verbs.

**Assets.** Cloud provider credentials, the age key path or command, the
Tailnet enrollment key, private manifests, approvals and SOPS documents, and
the operator machine itself.

**Inputs and callers.**

| Caller | How data enters Make | Who controls the value |
|---|---|---|
| Operator shell | `make <goal> K=V`, ambient environment | The operator; values are often copied from private files, notes or client names |
| `vpnd` | `K=V` words after `validate_kv` per-key charsets (`REQ-MAKE-KV-CHARSET`) | `vpnd` arguments and context |
| Internal controllers (`device_lifecycle_io.py`, `device_migration_io.py`, `recovery_runtime.py`, `fleet-maintenance.py`) | `make <goal> K=V` with values from private manifests (node alias, cohort, secrets path) | Manifest content |
| `ci-real-deploy.py` | `make <goal>` with a constructed environment, no `K=V` | Workflow inputs and secrets |
| Cron jobs from `install-operator-crons.sh` | Environment prefixes and one `make probe-payload-throttle HOST=...` | `.fleet.mk` values written into the crontab |
| CI workflows | Credential-free goals such as `make zizmor-check ZIZMOR_FORMAT=github` | Repository workflow text |

**What Make can do with the data.** A command-line value is a recursively
expanded Make variable. Make expands it when (a) any makefile line refers to it
in an expanded context (`:=`, a conditional, a function), (b) Make exports it to
a recipe environment, which it does by default for command-line variables, or
(c) a recipe contains `$(K)`, after which the shell also parses the text.
`MAKEFILES` from the environment makes Make read extra makefiles before the
`Makefile`. `MAKEFLAGS` from the environment carries flags and command-line
assignments. `SHELL` on the command line replaces the recipe interpreter.

### Measured Make behaviour

Probes on this machine (GNU Make 3.81, the macOS operator default). Toy
makefiles in a scratch directory, and a scratch copy of the real `Makefile`
with stub scripts and no `.fleet.mk`:

| Probe | Result |
|---|---|
| Toy: `override X_LITERAL := $(value X)`, `export X_LITERAL`, then `make t 'X=$(shell touch m)'` | `m` is created: the export of the original command-line `X` expands it |
| Toy: same plus `unexport X MAKEFLAGS MFLAGS` and `MAKEOVERRIDES :=` | `m` is not created |
| Toy: environment `ENVX='$(shell touch m)'`, no reference | not created: an environment value that no line refers to passes through unexpanded |
| Toy: environment `ENVZ='$(shell touch m)'` and `Z := $(ENVZ)` | created: a reference expands an environment value |
| Toy: `make t SHELL=/bin/echo` with recipe `@true` | prints `-c true`: a command-line `SHELL` replaces the recipe interpreter |
| Real `Makefile`: `make emit-incy CLIENT='$(shell touch m)' OUTPUT=out` | created |
| Real `Makefile`: `make emit-qr CLIENT='$(shell touch m)' TYPE=vless` | created |
| Real `Makefile`: `make emit-incy-config RECIPIENT='$(shell touch m)' OUTPUT=o` | created (the goal then fails for a missing input) |
| Real `Makefile`: `make observability-render OBSERVABILITY_ENVIRONMENT=staging OBSERVABILITY_HOST='$(shell touch m)'` | created |
| Real `Makefile`: `make emit-xray CLIENT='$(shell touch m)'` (control) | not created |
| Real `Makefile`: `make -n emit-incy CLIENT='$(shell touch m)' OUTPUT=o` | not created: `-n` builds no recipe environment |

CI runs the `tests/unit` Make tests on Ubuntu runners with GNU Make 4.x. Only
the `vpnd` package lane has macOS runners, so the Make tests run on 3.81 only on
operator machines. Make 4.x adds `--eval` in `MAKEFLAGS` and `.SHELLFLAGS`, which
3.81 does not have. The owner set GNU Make 4.x through `mise.toml` as the floor
(Q6), so the design targets 4.x only and refuses older Make.

## Goals / Non-Goals

- Goal: one declaration per goal group that states what the goal accepts, and
  one shared implementation that applies the boundary from it.
- Goal: uniform rules: one credential origin rule applied to each goal's
  declared credential set, one origin filter, one literal-character refusal,
  one set of unexported Make control variables, one arity rule.
- Goal: a drift test that makes a hand-written boundary fail CI.
- Goal: close the confirmed export defect in four goal families.
- Non-goal: replace the `Makefile` as the operator surface, or route operators
  through `vpnd` (AGENTS.md: the Makefile is the canonical surface; `vpnd` is
  never a replacement).
- Non-goal: change what any target program validates, or the argv it receives
  for a valid invocation.
- Non-goal: the recipe-interpolated variables of the exact-node verbs; they stay
  with `SCR-1792057680449496`, which can use the declaration once it exists.
- Non-goal: protect against a caller that controls `MAKEFILES`, `MAKEFLAGS`,
  `-f`, `-e` or `--eval`. Make acts on these before it reads the `Makefile`;
  only the caller can clear them (AGENTS.md prefix, `vpnd` `goal()`).

## Decisions

### Designs compared

**Design A — Make stays the only boundary; one declaration table and one
macro.** The top of the `Makefile` gets a declaration per goal group, for
example `_CALLER_INPUTS.recovery := ACTION RECOVERY_MANIFEST RECOVERY_APPROVAL`,
plus `_CALLER_CREDENTIALS.<group> :=` for each credentialed group (Q3) and
`_CALLER_CONTROL := MAKEFLAGS MFLAGS MAKEFILES GNUMAKEFLAGS`. One
`define caller_input_boundary` macro,
expanded with `$(eval $(call caller_input_boundary,<group>,<refusal label>))`,
does the checks and the handoff in a fixed order: arity; refusal of every
command-line or override-origin variable not in the declaration (Q2); refusal
of every name in the group's credential set whose origin is not `environment`
or `undefined`, which also catches a credential that `.fleet.mk` sets (`file`
origin); refusal of a declared input value that contains `$`, `'`, `"` or a
backtick, tested on `$(value V)` without expansion (Q4); in-place literal copy
of every declared input (`override V := $(value V)`), so that a later `$(V)`
reference in Make is also safe; `unexport` of the control variables;
`MAKEOVERRIDES :=`. A version guard at the top of the `Makefile` refuses GNU
Make older than 4.x (Q6) before any caller variable is read.
The `ifeq ... else ifneq` chain stays, because it is what keeps the early goals
away from `.fleet.mk`; each branch shrinks to the `$(eval ...)` line and its
recipes. Groups after the include use a second entry point that keeps the
default-or-literal copy for variables whose defaults come from `.fleet.mk`.

- Make still parses before the handoff: the command line (definitions only,
  not expanded), `MAKEFLAGS` and `MAKEFILES` from the environment, and the
  conditionals above the `$(eval ...)` line. No caller value is expanded if the
  macro is the first line of the branch.
- Origins: Make computes them with `$(origin)` in the same process; nothing
  crosses a process boundary, so nothing can spoof them.
- `make -n`: unchanged; it still prints the target script's argv.
- `make help` and `docs/reference/make-targets.md`: unchanged;
  `scripts/docs-reference.py` parses only the `help` recipe text.
- `vpnd`: unchanged `K=V` words; `validate_kv` stays as a second layer.
- CI callers: unchanged.
- Existing tests: unchanged for valid invocations. Ten test files assert refusal
  text ("exactly one ... goal", "must come from the environment", "accepts
  only", "must be literal values"); the macro takes the refusal label as an
  argument so the text stays the same.
- Cannot guarantee: a recipe that a future author writes with `$(V)` for a
  declared `V` still hands the literal text to the shell. The Q4 refusal stops
  quotes, `$` and backticks, but not `;`, `&`, `|` or spaces; the in-place copy
  stops Make expansion, not shell parsing. The drift test must also refuse
  `$(V)` in recipes of declared goals. `$(eval $(call ...))` needs `$$`
  escaping inside the macro, which is easy to get wrong; a mistake there
  affects every group at once, so the macro needs its own tests with hostile
  values. Grammar checks (enums, digests, paths) stay in recipe `case`
  statements or in the target programs.

**Design B — one Python entry point that the `Makefile` forwards to.** A
declared goal's branch keeps a short generic Make stanza: arity; capture of
every command-line variable with `$(value)` into `__MAKE_INPUT_<V>`; a
`__MAKE_INPUT_ORIGINS` list of `V:origin` pairs computed by `$(origin)`;
`unexport` of the originals and the control variables; `MAKEOVERRIDES :=`; then
`exec python3 scripts/make-dispatch.py <goal>`. The dispatcher holds the
declaration table with a typed grammar per input (enum, absolute path, alias,
digest, boolean), the credential list and the target argv template. It refuses
undeclared inputs, validates each value, builds argv, and runs the target
program without a shell, with an allow-listed environment.

- Make still parses before the handoff: the same as Design A, plus the generic
  stanza itself. A Python dispatcher cannot undo an expansion that Make has
  already done, so the stanza must be the first line of the branch, which is
  the Design A macro in a smaller form.
- Origins: command-line values arrive as `__MAKE_INPUT_*` and environment
  values as ordinary environment variables. The stanza must refuse or clear an
  environment-origin `__MAKE_INPUT_*`, or a caller can claim a command-line
  origin for an environment value. The dispatcher must trust the origin list
  that Make produced.
- `make -n`: prints only `python3 scripts/make-dispatch.py <goal>`; the target
  argv is no longer visible. A dispatcher `--explain` mode can print it, but
  `make -n` does not call it.
- `make help` and `docs/reference/make-targets.md`: unchanged; the dispatcher
  table could later generate input rows for the help page.
- `vpnd`: unchanged `K=V` words. Its `validate_kv` grammar and the dispatcher
  grammar would be two copies of one rule set unless `vpnd` imports the
  dispatcher table, which crosses the `vpnd` package boundary.
- CI callers: unchanged.
- Existing tests: the `*_make.py` tests keep passing if the dispatcher gives
  the stubs the same argv and the same refusal text; tests that read `make -n`
  output (`test_operator_verb_scope.py` style) need a different observation
  for migrated goals.
- Cannot guarantee: goals after the include whose defaults come from
  `.fleet.mk` (deploy, observability, backup-configure). `.fleet.mk` is trusted
  executable Make, so the dispatcher cannot compute those defaults without Make;
  either Make resolves them first (the Design A pattern stays for those goals)
  or `.fleet.mk` becomes a data file, which is an operator configuration change.
  Every invocation also pays one more Python start, and the boundary then spans
  two languages.

**Rejected — Design C: callers invoke the Python programs directly and the
`Makefile` keeps only goal aliases without `K=V`.** This removes the Make
expansion problem for those goals, but it breaks the documented
`make <goal> K=V` surface, the cron entries and the internal controllers, and it
moves the operator surface out of the `Makefile`, which AGENTS.md forbids.

### Recommendation

Adopt Design A. Both designs need the same first Make lines, because a
dispatcher cannot undo an expansion that Make already performed, so Design A is
also the first half of Design B. Design A removes the repetition and the
inconsistencies without a second language in the boundary, keeps `make -n` and
the existing tests, and works for the goals after the `.fleet.mk` include,
which Design B cannot handle without an operator configuration change. Typed
grammars stay where they are today, in the target programs, which already parse
their argv. Design B can follow later per goal, only where a central grammar
adds value.

### Owner decisions (recorded 2026-11-30)

- **Q1 — Design.** The owner left the choice to the proposal author: Design A,
  for the reasons in the recommendation above.
- **Q2 — Breaking refusal.** Accepted. Every declared goal refuses undeclared
  command-line and override-origin variables, including the 24 blocks that
  accept any extra assignment today. Each goal's accepted list is fixed in its
  declaration and reviewed in the step that migrates it.
- **Q3 — Credential sets.** Per goal. Each credentialed group declares
  `_CALLER_CREDENTIALS.<group>` with only the names its programs use, taken
  from today's 15 names (five UpCloud names, `HCLOUD_TOKEN`, four Scaleway
  names, `VULTR_API_KEY`, `TF_VAR_vultr_api_key`, `SOPS_AGE_KEY_FILE`,
  `SOPS_AGE_KEY_CMD`, `TAILSCALE_AUTH_KEY`). The macro applies one origin rule
  to the set. A credential name must not also be a declared input of any goal;
  the drift test enforces this. `HOME` keeps its separate rule for staging
  lifecycle goals.
- **Q4 — `$`/quote refusal.** Uniform. The macro refuses `$`, `'`, `"` and a
  backtick in every declared input value of every group. An input that must
  carry one of these characters moves to the environment or to a file path.
- **Q5 — Export defect.** Fixed in this change, as step 2, before the macro
  exists.
- **Q6 — Make version floor.** GNU Make 4.x, pinned in `mise.toml`. The
  `Makefile` refuses an older Make (`MAKE_VERSION` with a `default` origin and
  a major version below 4) before it reads any caller variable. Operators run
  `make` from a mise-activated shell or through `mise exec -- make`; the
  `vpnd` runner and the tests resolve `make` from `PATH`, so they need the
  same. CI Ubuntu runners already have 4.x.

## Contracts and ownership

- `Makefile`: the version guard, the declaration table, the macro and each
  migrated branch. A sibling change edits the `Makefile` now; no step starts
  before it merges.
- `mise.toml`: the GNU Make 4.x pin (step 3).
- `tests/unit/test_make_input_boundary.py` (new): the drift test, built from the
  Appendix B script, plus the macro tests.
- Existing boundary tests (`tests/unit/test_recovery_make.py`,
  `test_device_migration_make.py`, `test_hardware_age_make.py`,
  `test_payload_probe_make.py`, `test_disposable_liveness_make.py`,
  `test_staging_tailnet_recovery_make.py`,
  `test_tailnet_network_make_boundary.py`, `test_operator_automation.py`,
  `test_operator_maintenance.py` and the others that the drift test names): keep
  passing; a new refusal case is added in the step that migrates the group.
- `scripts/CLAUDE.md` and `scripts/DESIGN-NOTES.md`: one note on the
  declaration and the macro, replacing per-goal boundary prose where it exists.
- No Terraform root, Ansible role, cloud-init template, secrets schema,
  `vpnd` code or CI workflow changes. Documentation that tells operators to
  install tools (`mise install`) gains the Make pin in step 3. `docs/reference/make-targets.md` changes
  only if a help line changes.

## Risks / Trade-offs

- A macro error affects every migrated group → migrate one group per commit,
  keep its existing test unchanged, and test the macro itself with hostile
  values.
- Q2 refusals break an operator command that passes an undeclared variable →
  each step lists the accepted inputs of its group in the commit message and in
  `docs/reference/make-targets.md` where the help text names them.
- The drift test reads Make text with regular expressions and can miss an
  unusual spelling → it also asserts the expected group count, so an
  unrecognized block changes the count and fails.
- The 4.x floor refuses every goal for an operator, hook or `vpnd` call that
  resolves `/usr/bin/make` (3.81 on macOS) → the refusal names the fix
  (`mise install`, then a mise-activated shell); step 3 checks that the
  pre-commit hooks and `vpnd` resolve the pinned Make, and confirms that the
  mise backend for GNU Make installs on the macOS operator machine before the
  guard lands. If no mise backend installs it, step 3 stops and the owner
  decides again.
- The Q4 refusal can reject a value that a goal accepts today → each migration
  step searches the group's callers (runbooks, `vpnd`, controllers, cron
  entries) for such values and lists them in the commit message.

## Migration Plan

Each step is one commit, keeps every existing Make boundary test passing, and
can be reverted alone.

1. Add the drift test with the current inventory as a reviewed fixture (it
   documents today's differences and fails on any new hand-written block).
2. Close the export defect in `emit-incy`, `emit-incy-config`, `emit-qr` and the
   observability operator goals, with marker regression tests (Q5).
3. Pin GNU Make 4.x in `mise.toml` and add the version guard (Q6), then add the
   declaration table and the macro, and migrate `recovery` first: it is in the
   early chain, has three inputs, one program and an existing test
   (`tests/unit/test_recovery_make.py`), and today accepts undeclared
   command-line variables, so it also proves the Q2 refusal.
4. Migrate the other early-chain groups, one per commit.
5. Replace the three credential lists and the single-name checks with a
   per-goal credential set for each credentialed group (Q3).
6. Migrate the groups after the `.fleet.mk` include with the default-or-literal
   entry point, one per commit, merging the split blocks of each goal.
7. Shrink the drift fixture to the declaration only and update the notes.

Rollback: revert the step's commit; the drift fixture of step 1 names the group
that returned to a hand-written block. No step changes deployed state, so no
step needs a dry-run, staging or live rollback.

## Appendix A — Goal-group inventory at e9e905c5

Output of `python3 make_inventory.py Makefile table` (Appendix B). Columns: `one_goal` is the arity check (`words=1`, `exact`, or none); `command_line` is the refusal rule for command-line variables and the origin words it filters; `environment_only` lists variables that must have origin `environment` or `undefined`; `literal_copies` shows `SOURCE->DESTINATION` for a renamed copy, a bare name for an in-place copy, `(default-or-literal)` for the copy that keeps repository defaults, and `(derived)` for other `$(value)` uses; `unexport` lists unexported names; `makeoverrides` says whether the block clears `MAKEOVERRIDES`; `literal_char_check` says whether the block refuses `$` and quotes; `scripts` lists the programs that the goals' recipes run anywhere in the file.

| lines | goals | one_goal | command_line | environment_only | literal_copies | unexport | makeoverrides | literal_char_check | scripts |
|---|---|---|---|---|---|---|---|---|---|
| 3-9 | workspace-status | exact | reject all (command line) | - | - | - | kept | no | scripts/workspace-status.py |
| 10-19 | check-prereqs | words=1 | reject all (command line) | - | - | - | kept | no | scripts/check-prereqs.py |
| 20-72 | maintenance release-inputs operator-kit routine-backup operator-schedule | words=1 | allow-list (command line override): ACTION CONFIG OUTPUT PLAN APPROVAL ARCHIVE PROFILE JOB | - | JOB->OPERATOR_JOB_LITERAL ACTION->OPERATOR_ACTION_LITERAL CONFIG->OPERATOR_CONFIG_LITERAL OUTPUT->OPERATOR_OUTPUT_LITERAL PLAN->OPERATOR_PLAN_LITERAL APPROVAL->OPERATOR_APPROVAL_LITERAL ARCHIVE->OPERATOR_ARCHIVE_LITERAL PROFILE->OPERATOR_PROFILE_LITERAL | ACTION CONFIG OUTPUT PLAN APPROVAL ARCHIVE PROFILE JOB MAKEFILES MAKEFLAGS GNUMAKEFLAGS MFLAGS | cleared | no | scripts/fleet-maintenance.py scripts/operator-context.py scripts/operator-kit.py scripts/operator-schedule.py scripts/release-inputs.py |
| 73-82 | operator-release-check operator-diagnostics operator-kit-check operator-kit-seal operator-kit-verify-backup | words=1 | reject all (command line) | - | - | - | kept | no | scripts/operator-maintenance.py |
| 83-94 | repository-policy-plan repository-policy-apply | words=1 | reject all (command line) | - | - | - | kept | no | scripts/configure-repository.py |
| 95-112 | recovery | exact | none | - | ACTION->RECOVERY_ACTION_LITERAL RECOVERY_MANIFEST->RECOVERY_MANIFEST_LITERAL RECOVERY_APPROVAL->RECOVERY_APPROVAL_LITERAL | ACTION RECOVERY_MANIFEST RECOVERY_APPROVAL MAKEFLAGS MFLAGS | cleared | no | scripts/recovery.py |
| 113-130 | device-lifecycle | exact | none | - | ACTION->DEVICE_COMMAND_LITERAL DEVICE_MANIFEST->DEVICE_MANIFEST_LITERAL DEVICE_APPROVAL->DEVICE_APPROVAL_LITERAL | ACTION DEVICE_MANIFEST DEVICE_APPROVAL MAKEFLAGS MFLAGS | cleared | no | scripts/device-lifecycle.py |
| 131-155 | device-migration | exact | none | - | ACTION->MIGRATION_ACTION_LITERAL DEVICE_MIGRATION_PLAN->MIGRATION_PLAN_LITERAL DEVICE_MIGRATION_APPROVAL->MIGRATION_APPROVAL_LITERAL MIGRATION_RECEIPT->MIGRATION_RECEIPT_LITERAL MIGRATION_CLIENT->MIGRATION_CLIENT_LITERAL MIGRATION_REASON->MIGRATION_REASON_LITERAL | ACTION DEVICE_MIGRATION_PLAN DEVICE_MIGRATION_APPROVAL MIGRATION_RECEIPT MIGRATION_CLIENT MIGRATION_REASON MAKEFLAGS MFLAGS | cleared | no | scripts/device-migration.py |
| 156-199 | probe-payload-throttle | exact | none | - | HOST->PAYLOAD_HOST_LITERAL PORT->PAYLOAD_PORT_LITERAL SIZES->PAYLOAD_SIZES_LITERAL ASN->PAYLOAD_ASN_LITERAL SOCKS_PORT->PAYLOAD_SOCKS_PORT_LITERAL UPLOAD->PAYLOAD_UPLOAD_LITERAL CA_FILE->PAYLOAD_CA_FILE_LITERAL SCHEME->PAYLOAD_SCHEME_LITERAL ECHO_PATH->PAYLOAD_ECHO_PATH_LITERAL TIMEOUT->PAYLOAD_TIMEOUT_LITERAL NO_STATE->PAYLOAD_NO_STATE_LITERAL CONNECTION->PAYLOAD_CONNECTION_LITERAL STREAM_TOTAL->PAYLOAD_STREAM_TOTAL_LITERAL STREAM_CHUNK->PAYLOAD_STREAM_CHUNK_LITERAL UPLOAD_SIZES->PAYLOAD_UPLOAD_SIZES_LITERAL IDLE->PAYLOAD_IDLE_LITERAL | HOST PORT SIZES ASN SOCKS_PORT UPLOAD CA_FILE SCHEME ECHO_PATH TIMEOUT NO_STATE CONNECTION STREAM_TOTAL STREAM_CHUNK UPLOAD_SIZES IDLE MAKEFLAGS MFLAGS | cleared | no | scripts/probe-payload-throttle.sh |
| 200-218 | setup-yubikey | exact | none | - | YUBIKEY_SERIAL->YUBIKEY_SERIAL_LITERAL YUBIKEY_SLOT->YUBIKEY_SLOT_LITERAL YUBIKEY_GENERATE->YUBIKEY_GENERATE_LITERAL REENCRYPT->YUBIKEY_REENCRYPT_LITERAL | YUBIKEY_SERIAL YUBIKEY_SLOT YUBIKEY_GENERATE REENCRYPT MAKEFLAGS MFLAGS | cleared | no | scripts/setup-yubikey-age.sh |
| 219-242 | emit-xray | exact | none | - | CLIENT->XHTTP_CLIENT_LITERAL HOSTS->XHTTP_HOSTS_LITERAL COHORTS->XHTTP_COHORTS_LITERAL SOPS_FILE->XHTTP_SOPS_LITERAL SOPS_FILES->XHTTP_SOPS_FILES_LITERAL SECRETS_FILE->XHTTP_SECRETS_LITERAL PROVIDER->XHTTP_PROVIDER_LITERAL ENV->XHTTP_ENV_LITERAL | CLIENT HOSTS COHORTS SOPS_FILE SOPS_FILES SECRETS_FILE PROVIDER ENV MAKEFLAGS MFLAGS | cleared | no | scripts/emit-singbox.sh |
| 243-258 | issue-hysteria-ech | words=1 | none | - | SOPS_FILE->HYSTERIA_ECH_SOPS_LITERAL HYSTERIA_BINARY->HYSTERIA_ECH_BINARY_LITERAL HYSTERIA_ECH_PUBLIC_NAME->HYSTERIA_ECH_PUBLIC_LITERAL HYSTERIA_ECH_INNER_NAME->HYSTERIA_ECH_INNER_LITERAL | SOPS_FILE HYSTERIA_BINARY HYSTERIA_ECH_PUBLIC_NAME HYSTERIA_ECH_INNER_NAME MAKEFLAGS MFLAGS | cleared | no | scripts/hysteria_ech.py |
| 259-281 | awg-issue awg-revoke | words=1 | none | - | CLIENT->AWG_CLIENT_LITERAL SOPS_FILE->AWG_SOPS_FILE_LITERAL PROVIDER->AWG_PROVIDER_LITERAL ENV->AWG_ENV_LITERAL AWG_INSTANCE->AWG_INSTANCE_LITERAL COHORT->AWG_COHORT_LITERAL | CLIENT SOPS_FILE PROVIDER ENV AWG_INSTANCE COHORT MAKEFLAGS MFLAGS | cleared | no | scripts/audit-log.sh scripts/awg_client.py |
| 282-306 | prepare-disposable-promotion-intent | exact | reject all (command line override) | - | PROMOTION_LIVENESS_CONFIG->PROMOTION_LIVENESS_CONFIG_LITERAL PROMOTION_CLIENT->PROMOTION_CLIENT_LITERAL PROMOTION_COHORT->PROMOTION_COHORT_LITERAL PROMOTION_SOPS_FILE->PROMOTION_SOPS_FILE_LITERAL PROMOTION_AGE_KEY_FILE->PROMOTION_AGE_KEY_FILE_LITERAL PROMOTION_AWG_KEY_FILE->PROMOTION_AWG_KEY_FILE_LITERAL PROMOTION_EXECUTOR_MANIFEST->PROMOTION_EXECUTOR_MANIFEST_LITERAL PROMOTION_CLEANUP_MANIFEST->PROMOTION_CLEANUP_MANIFEST_LITERAL PROMOTION_OUTPUT_DIR->PROMOTION_OUTPUT_DIR_LITERAL | PROMOTION_LIVENESS_CONFIG PROMOTION_CLIENT PROMOTION_COHORT PROMOTION_SOPS_FILE PROMOTION_AGE_KEY_FILE PROMOTION_AWG_KEY_FILE PROMOTION_EXECUTOR_MANIFEST PROMOTION_CLEANUP_MANIFEST PROMOTION_OUTPUT_DIR MAKEFLAGS MFLAGS | kept | no | scripts/prepare-disposable-promotion-intent.py |
| 310-312 | deploy-canary | - | none | - | - | - | kept | no | - |
| 315-320 | bootstrap-secrets | - | none | - | XHTTP_PORT->BOOTSTRAP_XHTTP_PORT_LITERAL XHTTP_PORT | XHTTP_PORT | kept | no | scripts/bootstrap-secrets.sh scripts/new-client.sh |
| 322-335 | naive-issue naive-revoke naive-readout | words=1 | none | - | CLIENT->NAIVE_CLIENT_LITERAL SOPS_FILE->NAIVE_SOPS_FILE_LITERAL OUTPUT->NAIVE_OUTPUT_LITERAL CLIENT SOPS_FILE OUTPUT | CLIENT SOPS_FILE OUTPUT MAKEFLAGS MFLAGS | cleared | no | scripts/naive-client.py |
| 337-351 | observability-pki-prepare | words=1 | allow-list (command line override): OBSERVABILITY_PKI_CONFIG OBSERVABILITY_PKI_OUTPUT | - | OBSERVABILITY_PKI_CONFIG->OBSERVABILITY_PKI_CONFIG_LITERAL OBSERVABILITY_PKI_OUTPUT->OBSERVABILITY_PKI_OUTPUT_LITERAL | OBSERVABILITY_PKI_CONFIG OBSERVABILITY_PKI_OUTPUT MAKEFLAGS MFLAGS | cleared | no | scripts/prepare-observability-pki.py |
| 356-375 | observability-staging-acceptance | words=1 | allow-list (command line override): OBSERVABILITY_STAGING_ACCEPTANCE_MANIFEST OBSERVABILITY_STAGING_ACCEPTANCE_JOURNAL OBSERVABILITY_STAGING_ACCEPTANCE_RECEIPTS | - | OBSERVABILITY_STAGING_ACCEPTANCE_MANIFEST->OBSERVABILITY_STAGING_ACCEPTANCE_MANIFEST_LITERAL OBSERVABILITY_STAGING_ACCEPTANCE_JOURNAL->OBSERVABILITY_STAGING_ACCEPTANCE_JOURNAL_LITERAL OBSERVABILITY_STAGING_ACCEPTANCE_RECEIPTS->OBSERVABILITY_STAGING_ACCEPTANCE_RECEIPTS_LITERAL | OBSERVABILITY_STAGING_ACCEPTANCE_MANIFEST OBSERVABILITY_STAGING_ACCEPTANCE_JOURNAL OBSERVABILITY_STAGING_ACCEPTANCE_RECEIPTS MAKEFLAGS MFLAGS | cleared | no | scripts/observability-staging-acceptance.py |
| 378-399 | observability-staging-prepare observability-staging-materialize | words=1 | allow-list (command line override): OBSERVABILITY_STAGING_ROOT OBSERVABILITY_STAGING_CONFIG OBSERVABILITY_STAGING_TELEGRAM_INPUT | - | OBSERVABILITY_STAGING_ROOT->OBSERVABILITY_STAGING_ROOT_LITERAL OBSERVABILITY_STAGING_CONFIG->OBSERVABILITY_STAGING_CONFIG_LITERAL OBSERVABILITY_STAGING_TELEGRAM_INPUT->OBSERVABILITY_STAGING_TELEGRAM_INPUT_LITERAL | OBSERVABILITY_STAGING_ROOT OBSERVABILITY_STAGING_CONFIG OBSERVABILITY_STAGING_TELEGRAM_INPUT MAKEFLAGS MFLAGS | cleared | no | scripts/prepare-observability-staging.py |
| 402-427 | observability-staging-cleanup-preflight observability-staging-cleanup-snapshot observability-staging-cleanup-seal observability-staging-cleanup-validate observability-staging-cleanup | words=1 | allow-list (command line override): OBSERVABILITY_STAGING_CLEANUP_JOURNAL OBSERVABILITY_STAGING_CLEANUP_SNAPSHOT OBSERVABILITY_STAGING_CLEANUP_APPROVAL OBSERVABILITY_STAGING_CLEANUP_MANIFEST OBSERVABILITY_STAGING_CLEANUP_RECEIPT | UPCLOUD_TOKEN UPCLOUD_USERNAME UPCLOUD_PASSWORD UPCLOUD_API_USERNAME UPCLOUD_API_PASSWORD HCLOUD_TOKEN SCW_ACCESS_KEY SCW_SECRET_KEY SCW_DEFAULT_PROJECT_ID SCW_DEFAULT_ORGANIZATION_ID | OBSERVABILITY_STAGING_CLEANUP_JOURNAL->OBSERVABILITY_STAGING_CLEANUP_JOURNAL_LITERAL OBSERVABILITY_STAGING_CLEANUP_SNAPSHOT->OBSERVABILITY_STAGING_CLEANUP_SNAPSHOT_LITERAL OBSERVABILITY_STAGING_CLEANUP_APPROVAL->OBSERVABILITY_STAGING_CLEANUP_APPROVAL_LITERAL OBSERVABILITY_STAGING_CLEANUP_MANIFEST->OBSERVABILITY_STAGING_CLEANUP_MANIFEST_LITERAL OBSERVABILITY_STAGING_CLEANUP_RECEIPT->OBSERVABILITY_STAGING_CLEANUP_RECEIPT_LITERAL | OBSERVABILITY_STAGING_CLEANUP_JOURNAL OBSERVABILITY_STAGING_CLEANUP_SNAPSHOT OBSERVABILITY_STAGING_CLEANUP_APPROVAL OBSERVABILITY_STAGING_CLEANUP_MANIFEST OBSERVABILITY_STAGING_CLEANUP_RECEIPT MAKEFLAGS MFLAGS | cleared | no | scripts/observability-staging-cleanup.py |
| 429-442 | render-console-bootstrap | words=1 | allow-list (command line override): CONSOLE_BOOTSTRAP_CONFIG | - | CONSOLE_BOOTSTRAP_CONFIG | MAKEFLAGS MFLAGS TAILSCALE_AUTH_KEY | cleared | no | scripts/render-console-bootstrap.py |
| 446-477 | bootstrap-tailnet inspect-tailnet-bootstrap | words=1 | allow-list (command line override): ANSIBLE_LIMIT TAILNET_BOOTSTRAP_CONFIG | TAILSCALE_AUTH_KEY | ANSIBLE_LIMIT->BOOTSTRAP_TARGET TAILNET_BOOTSTRAP_CONFIG TAILSCALE_AUTH_KEY ENV PROVIDER HOME | TAILSCALE_AUTH_KEY ANSIBLE_LIMIT MAKEFLAGS MFLAGS | cleared | no | scripts/bootstrap-tailnet.py scripts/inspect-tailnet-bootstrap.py |
| 482-516 | staging-tailnet-controller-loss-test staging-tailnet-reboot-recovery-test | words=1 | allow-list (command line override): ANSIBLE_LIMIT TAILNET_RECOVERY_CONFIG | TAILSCALE_AUTH_KEY | ANSIBLE_LIMIT->TAILNET_RECOVERY_TARGET TAILNET_RECOVERY_CONFIG TAILSCALE_AUTH_KEY ENV PROVIDER HOME | TAILSCALE_AUTH_KEY ANSIBLE_LIMIT MAKEFLAGS MFLAGS | cleared | no | scripts/staging-tailnet-recovery.py |
| 521-549 | network-exposure-review | words=1 | allow-list (command line override): NETWORK_EXPOSURE_CONFIG ANSIBLE_LIMIT | - | NETWORK_EXPOSURE_CONFIG ANSIBLE_LIMIT ENV PROVIDER HOME | - | cleared | yes | scripts/network-exposure-review-controller.py |
| 554-588 | tailnet-network-promote | words=1 | allow-list (command line override): TAILNET_NETWORK_CONFIG | UPCLOUD_TOKEN | TAILNET_NETWORK_CONFIG ENV PROVIDER HOME UPCLOUD_TOKEN | UPCLOUD_USERNAME UPCLOUD_PASSWORD UPCLOUD_API_USERNAME UPCLOUD_API_PASSWORD MAKEFLAGS MFLAGS | cleared | yes | scripts/tailnet-network-controller.py |
| 593-653 | prepare-disposable-liveness provision-disposable-liveness-runtime install-disposable-liveness-sentinel protocol-liveness-disposable deonboard-disposable-liveness retire-expired-disposable-liveness | words=1 | allow-list (command line override): EXECUTOR_PROFILE EXECUTOR_MANIFEST EXECUTOR_RECEIPT RUNTIME_WORK_DIR STAGING_TRUST_ANCHOR LIVENESS_CONFIG SENTINEL CLIENT EXECUTOR_BINDING STAGING_CLEANUP_MANIFEST HOSTS COHORTS STAGING_POST_DESTROY_EVIDENCE LIVENESS_SENTINEL_REGISTRY SOPS_FILE DEONBOARD_EVIDENCE BOUND_CLEANUP_MANIFEST REISSUED_CLEANUP_MANIFEST | - | EXECUTOR_PROFILE EXECUTOR_RECEIPT EXECUTOR_MANIFEST RUNTIME_WORK_DIR STAGING_TRUST_ANCHOR EXECUTOR_BINDING STAGING_CLEANUP_MANIFEST STAGING_POST_DESTROY_EVIDENCE DEONBOARD_EVIDENCE BOUND_CLEANUP_MANIFEST REISSUED_CLEANUP_MANIFEST LIVENESS_CONFIG LIVENESS_SENTINEL_REGISTRY SENTINEL CLIENT SOPS_FILE HOSTS COHORTS ENV PROVIDER HOME | MAKEFLAGS MFLAGS | cleared | yes | scripts/disposable_liveness_executor.py scripts/install_liveness_sentinel.py scripts/protocol-liveness.py scripts/provision-disposable-liveness-runtime.py |
| 658-700 | retire-unbound-staging-client retire-unbound-staging-executor | words=1 | allow-list (command line override): UNBOUND_STAGING_INTENT STAGING_CLEANUP_MANIFEST STAGING_POST_DESTROY_EVIDENCE SOPS_FILE UNBOUND_CLIENT_JOURNAL UNBOUND_CLIENT_RECEIPT UNBOUND_EXECUTOR_RECEIPT | SOPS_AGE_KEY_FILE SOPS_AGE_KEY_CMD UPCLOUD_USERNAME UPCLOUD_PASSWORD UPCLOUD_API_USERNAME UPCLOUD_API_PASSWORD UPCLOUD_TOKEN VULTR_API_KEY TF_VAR_vultr_api_key HCLOUD_TOKEN SCW_ACCESS_KEY SCW_SECRET_KEY SCW_DEFAULT_PROJECT_ID TAILSCALE_AUTH_KEY | UNBOUND_STAGING_INTENT STAGING_CLEANUP_MANIFEST STAGING_POST_DESTROY_EVIDENCE SOPS_FILE UNBOUND_CLIENT_JOURNAL UNBOUND_CLIENT_RECEIPT UNBOUND_EXECUTOR_RECEIPT ENV PROVIDER HOME | MAKEFLAGS MFLAGS UPCLOUD_USERNAME UPCLOUD_PASSWORD UPCLOUD_API_USERNAME UPCLOUD_API_PASSWORD UPCLOUD_TOKEN VULTR_API_KEY TF_VAR_vultr_api_key HCLOUD_TOKEN SCW_ACCESS_KEY SCW_SECRET_KEY SCW_DEFAULT_PROJECT_ID TAILSCALE_AUTH_KEY | cleared | yes | scripts/retire-unbound-staging-client.py scripts/retire-unbound-staging-executor.py |
| 702-707 | staging-cleanup-manifest staging-cleanup-reissue staging-destroy | - | none | HOME | HOME | - | kept | no | scripts/destroy.sh scripts/staging-cleanup-guard.py scripts/vultr-staging-cleanup-guard.py |
| 711-713 | blue-green | - | none | - | - | - | kept | no | scripts/blue-green.sh |
| 717-720 | deploy dry-run deploy-canary blue-green backup-configure install-ssh-recovery staging-cleanup-manifest staging-cleanup-reissue staging-destroy prepare-disposable-liveness provision-disposable-liveness-runtime install-disposable-liveness-sentinel protocol-liveness-disposable deonboard-disposable-liveness retire-expired-disposable-liveness | - | none | - | ENV PROVIDER | - | kept | no | scripts/backup-configure.py scripts/blue-green.sh scripts/deploy-controller.py scripts/destroy.sh scripts/disposable_liveness_executor.py scripts/install-sshd-recovery.py scripts/install_liveness_sentinel.py scripts/protocol-liveness.py scripts/provision-disposable-liveness-runtime.py scripts/staging-cleanup-guard.py scripts/vultr-staging-cleanup-guard.py |
| 725-764 | staging-cleanup-manifest staging-cleanup-reissue staging-destroy | words=1 | none | UPCLOUD_USERNAME UPCLOUD_PASSWORD UPCLOUD_API_USERNAME UPCLOUD_API_PASSWORD UPCLOUD_TOKEN VULTR_API_KEY TF_VAR_vultr_api_key | VULTR_API_KEY UPCLOUD_USERNAME UPCLOUD_PASSWORD UPCLOUD_API_USERNAME->UPCLOUD_USERNAME UPCLOUD_API_PASSWORD->UPCLOUD_PASSWORD UPCLOUD_TOKEN | UPCLOUD_USERNAME UPCLOUD_PASSWORD UPCLOUD_API_USERNAME UPCLOUD_API_PASSWORD UPCLOUD_TOKEN VULTR_API_KEY TF_VAR_vultr_api_key | kept | no | scripts/destroy.sh scripts/staging-cleanup-guard.py scripts/vultr-staging-cleanup-guard.py |
| 768-776 | deploy dry-run deploy-canary tailnet-network-promote | - | none | TAILSCALE_AUTH_KEY | TAILSCALE_AUTH_KEY | - | kept | no | scripts/deploy-controller.py scripts/tailnet-network-controller.py |
| 1134-1143 | rotate-credentials rotate-credentials-check rollback-xray rollback-config require-exact-node | - | none | - | ANSIBLE_LIMIT->EXACT_NODE_ALIAS | ANSIBLE_LIMIT | kept | no | ansible-playbook scripts/audit-log.sh |
| 1190-1204 | deploy dry-run deploy-canary | - | none | - | ANSIBLE_LIMIT ANSIBLE_TAGS SKIP_PRECHECK SECRETS_FILE(default-or-literal) ANSIBLE_EXTRA_VARS_FILE(default-or-literal) INSPECT_KNOWN_HOSTS(default-or-literal) ANSIBLE_INVENTORY(default-or-literal) DEPLOY_SSH_CONTEXTS_FILE DEPLOY_CI_TAILNET_HANDOFF DEPLOY_PROMOTION_CONFIG_FILE DEPLOY_SSH_BASELINE_FAILURE_RECEIPTS_FILE DEPLOY_REQUIRE_NO_CHANGES TAILNET_NETWORK_CONFIG | - | kept | no | scripts/deploy-controller.py |
| 1237-1246 | backup-configure | exact | none | - | ANSIBLE_LIMIT SECRETS_FILE(default-or-literal) ANSIBLE_EXTRA_VARS_FILE(default-or-literal) | - | kept | no | scripts/backup-configure.py |
| 1344-1362 | install-ssh-recovery | words=1 | none | - | ANSIBLE_DEBUG ANSIBLE_LIMIT->SSH_RECOVERY_TARGET SSH_RECOVERY_EXCLUSIVE_WINDOW->SSH_RECOVERY_WINDOW SSH_RECOVERY_INVENTORY SSH_RECOVERY_INVENTORY_SECTION SSH_RECOVERY_KNOWN_HOSTS | ANSIBLE_LIMIT SSH_RECOVERY_EXCLUSIVE_WINDOW MAKEFLAGS MFLAGS | cleared | no | scripts/install-sshd-recovery.py |
| 1364-1372 | migrate-ssh-ownership | words=1 | none | - | SSH_OWNERSHIP_CONFIG | MAKEFLAGS MFLAGS | cleared | no | scripts/ssh-ownership.py |
| 1425-1429 | staging-cleanup-manifest staging-cleanup-reissue staging-destroy | - | none | - | - | MAKEFLAGS MFLAGS | cleared | no | scripts/destroy.sh scripts/staging-cleanup-guard.py scripts/vultr-staging-cleanup-guard.py |
| 1478-1482 | emit-incy | - | none | - | CLIENT->INCY_CLIENT_LITERAL OUTPUT->INCY_OUTPUT_LITERAL | - | kept | no | scripts/emit-singbox.sh |
| 1490-1494 | emit-incy-config | - | none | - | RECIPIENT->INCY_RECIPIENT_LITERAL OUTPUT->INCY_CONFIG_OUTPUT_LITERAL | - | kept | no | scripts/incy_config.py |
| 1940-1945 | emit-qr | - | none | - | CLIENT->QR_CLIENT_LITERAL TYPE->QR_TYPE_LITERAL OUT->QR_OUT_LITERAL | - | kept | no | scripts/emit-qr.sh |
| 2053-2056 | prepare-disposable-liveness provision-disposable-liveness-runtime install-disposable-liveness-sentinel protocol-liveness-disposable deonboard-disposable-liveness retire-expired-disposable-liveness | - | none | - | - | HOSTS COHORTS SOPS_FILES ANSIBLE_LIMIT ANSIBLE_EXTRA_VARS_FILE DESTROY_ARGS | kept | no | scripts/disposable_liveness_executor.py scripts/install_liveness_sentinel.py scripts/protocol-liveness.py scripts/provision-disposable-liveness-runtime.py |
| 2168-2172 | install-operator-crons | - | none | - | - | - | kept | no | scripts/install-operator-crons.sh |
| 2187-2218 | observability-render observability-check observability-validate observability-status observability-host-bootstrap observability-drill observability-deploy observability-rotate observability-rollback observability-remove observability-silence-create observability-silence-delete | words=1 | none | - | OBSERVABILITY_INVENTORY(default-or-literal)->OBSERVABILITY_INVENTORY_LITERAL OBSERVABILITY_HOST->OBSERVABILITY_HOST_LITERAL OBSERVABILITY_ENVIRONMENT(default-or-literal)->OBSERVABILITY_ENVIRONMENT_LITERAL OBSERVABILITY_COMPONENT->OBSERVABILITY_COMPONENT_LITERAL OBSERVABILITY_KNOWN_HOSTS(default-or-literal)->OBSERVABILITY_KNOWN_HOSTS_LITERAL OBSERVABILITY_SECRETS_FILE(default-or-literal)->OBSERVABILITY_SECRETS_LITERAL OBSERVABILITY_VARS->OBSERVABILITY_VARS_LITERAL OBSERVABILITY_ROLLBACK_MANIFEST->OBSERVABILITY_ROLLBACK_MANIFEST_LITERAL OBSERVABILITY_SILENCE_OWNER->OBSERVABILITY_SILENCE_OWNER_LITERAL OBSERVABILITY_DRILL_RECEIPT->OBSERVABILITY_DRILL_RECEIPT_LITERAL OBSERVABILITY_SILENCE_REQUEST->OBSERVABILITY_SILENCE_REQUEST_LITERAL OBSERVABILITY_SILENCE_ID->OBSERVABILITY_SILENCE_ID_LITERAL OBSERVABILITY_BOOTSTRAP_CHECK->OBSERVABILITY_BOOTSTRAP_CHECK_LITERAL | OBSERVABILITY_SILENCE_OWNER OBSERVABILITY_SILENCE_REQUEST OBSERVABILITY_SILENCE_ID OBSERVABILITY_BOOTSTRAP_CHECK OBSERVABILITY_DRILL_RECEIPT MAKEFLAGS MFLAGS | cleared | no | scripts/observability-operator.py |
| 2351-2362 | blue-green | - | none | - | ENV->BLUE_GREEN_REQUESTED_ENV BLUE_ENV BLUE_GREEN_SOURCE_ENV(derived) GREEN_ENV GREEN_SOPS_FILE DEVICE_MIGRATION_PLAN DEVICE_MIGRATION_APPROVAL BLUE_COHORT GREEN_COHORT | - | kept | no | scripts/blue-green.sh |

### Script summary

```text
lines=2388 groups=46 goals_in_groups=83
goals in more than one group:
  deploy-canary: 310-312, 717-720, 768-776, 1190-1204
  tailnet-network-promote: 554-588, 768-776
  prepare-disposable-liveness: 593-653, 717-720, 2053-2056
  provision-disposable-liveness-runtime: 593-653, 717-720, 2053-2056
  install-disposable-liveness-sentinel: 593-653, 717-720, 2053-2056
  protocol-liveness-disposable: 593-653, 717-720, 2053-2056
  deonboard-disposable-liveness: 593-653, 717-720, 2053-2056
  retire-expired-disposable-liveness: 593-653, 717-720, 2053-2056
  staging-cleanup-manifest: 702-707, 717-720, 725-764, 1425-1429
  staging-cleanup-reissue: 702-707, 717-720, 725-764, 1425-1429
  staging-destroy: 702-707, 717-720, 725-764, 1425-1429
  blue-green: 711-713, 717-720, 2351-2362
  deploy: 717-720, 768-776, 1190-1204
  dry-run: 717-720, 768-776, 1190-1204
  backup-configure: 717-720, 1237-1246
  install-ssh-recovery: 717-720, 1344-1362
one_goal: exact=9 [3-9, 95-112, 113-130, 131-155, 156-199, 200-218, 219-242, 282-306, 1237-1246]; words=1=22 [10-19, 20-72, 73-82, 83-94, 243-258, 259-281, 322-335, 337-351, 356-375, 378-399, 402-427, 429-442, 446-477, 482-516, 521-549, 554-588, 593-653, 658-700, 725-764, 1344-1362, 1364-1372, 2187-2218]; -=15 [310-312, 315-320, 702-707, 711-713, 717-720, 768-776, 1134-1143, 1190-1204, 1425-1429, 1478-1482, 1490-1494, 1940-1945, 2053-2056, 2168-2172, 2351-2362]
makeoverrides: kept=21 [3-9, 10-19, 73-82, 83-94, 282-306, 310-312, 315-320, 702-707, 711-713, 717-720, 725-764, 768-776, 1134-1143, 1190-1204, 1237-1246, 1478-1482, 1490-1494, 1940-1945, 2053-2056, 2168-2172, 2351-2362]; cleared=25 [20-72, 95-112, 113-130, 131-155, 156-199, 200-218, 219-242, 243-258, 259-281, 322-335, 337-351, 356-375, 378-399, 402-427, 429-442, 446-477, 482-516, 521-549, 554-588, 593-653, 658-700, 1344-1362, 1364-1372, 1425-1429, 2187-2218]
literal_char_check: no=42 [3-9, 10-19, 20-72, 73-82, 83-94, 95-112, 113-130, 131-155, 156-199, 200-218, 219-242, 243-258, 259-281, 282-306, 310-312, 315-320, 322-335, 337-351, 356-375, 378-399, 402-427, 429-442, 446-477, 482-516, 702-707, 711-713, 717-720, 725-764, 768-776, 1134-1143, 1190-1204, 1237-1246, 1344-1362, 1364-1372, 1425-1429, 1478-1482, 1490-1494, 1940-1945, 2053-2056, 2168-2172, 2187-2218, 2351-2362]; yes=4 [521-549, 554-588, 593-653, 658-700]
command_line: reject all (command line)=4 [3-9, 10-19, 73-82, 83-94]; allow-list (command line override)=12 [20-72, 337-351, 356-375, 378-399, 402-427, 429-442, 446-477, 482-516, 521-549, 554-588, 593-653, 658-700]; none=29 [95-112, 113-130, 131-155, 156-199, 200-218, 219-242, 243-258, 259-281, 310-312, 315-320, 322-335, 702-707, 711-713, 717-720, 725-764, 768-776, 1134-1143, 1190-1204, 1237-1246, 1344-1362, 1364-1372, 1425-1429, 1478-1482, 1490-1494, 1940-1945, 2053-2056, 2168-2172, 2187-2218, 2351-2362]; reject all (command line override)=1 [282-306]
environment-only lists:
  [402-427] 10: UPCLOUD_TOKEN UPCLOUD_USERNAME UPCLOUD_PASSWORD UPCLOUD_API_USERNAME UPCLOUD_API_PASSWORD HCLOUD_TOKEN SCW_ACCESS_KEY SCW_SECRET_KEY SCW_DEFAULT_PROJECT_ID SCW_DEFAULT_ORGANIZATION_ID
  [446-477, 482-516, 768-776] 1: TAILSCALE_AUTH_KEY
  [554-588] 1: UPCLOUD_TOKEN
  [658-700] 14: SOPS_AGE_KEY_FILE SOPS_AGE_KEY_CMD UPCLOUD_USERNAME UPCLOUD_PASSWORD UPCLOUD_API_USERNAME UPCLOUD_API_PASSWORD UPCLOUD_TOKEN VULTR_API_KEY TF_VAR_vultr_api_key HCLOUD_TOKEN SCW_ACCESS_KEY SCW_SECRET_KEY SCW_DEFAULT_PROJECT_ID TAILSCALE_AUTH_KEY
  [702-707] 1: HOME
  [725-764] 7: UPCLOUD_USERNAME UPCLOUD_PASSWORD UPCLOUD_API_USERNAME UPCLOUD_API_PASSWORD UPCLOUD_TOKEN VULTR_API_KEY TF_VAR_vultr_api_key
unexported Make control variables: MAKEFLAGS=25; MFLAGS=25; MAKEFILES=1; GNUMAKEFLAGS=1
  MAKEFILES/GNUMAKEFLAGS only in: 20-72
copied to a renamed literal but the original is neither unexported nor in-place overridden:
  1478-1482 emit-incy: CLIENT OUTPUT
  1490-1494 emit-incy-config: RECIPIENT OUTPUT
  1940-1945 emit-qr: CLIENT TYPE OUT
  2187-2218 observability-render observability-check observability-validate observability-status observability-host-bootstrap observability-drill observability-deploy observability-rotate observability-rollback observability-remove observability-silence-create observability-silence-delete: OBSERVABILITY_HOST OBSERVABILITY_COMPONENT OBSERVABILITY_VARS OBSERVABILITY_ROLLBACK_MANIFEST
  2351-2362 blue-green: ENV
```

## Appendix B — Inventory script

Standard library only. Run `python3 make_inventory.py Makefile table` or `... summary`. Step 1 of tasks.md turns it into the drift test.

```python
#!/usr/bin/env python3
"""Inventory the goal-conditional input handling of a Makefile.

A goal group is a conditional block that selects goals with
`ifneq ($(filter G...,$(MAKECMDGOALS)),)` or `ifeq ($(MAKECMDGOALS),G)` and
is not inside another goal group. Usage: make_inventory.py Makefile
"""
import re
import sys
from collections import defaultdict
from pathlib import Path

LINES = Path(sys.argv[1]).read_text().splitlines()
GOAL_VARS = {}
for text in LINES:
    m = re.match(r"^(_\w+_GOALS)\s*:?=\s*(.*)$", text)
    if m:
        GOAL_VARS[m.group(1)] = m.group(2).split()

OPEN = re.compile(r"^\s*(?:else\s+)?(?:ifeq|ifneq|ifdef|ifndef)\b")
ELSE = re.compile(r"^\s*else\b")
END = re.compile(r"^\s*endif\b")
GROUP_FILTER = re.compile(r"^\s*(?:else\s+)?ifneq \(\$\(filter ([^,]+),\$\(MAKECMDGOALS\)\)\s*,\s*\)")
GROUP_EXACT = re.compile(r"^\s*(?:else\s+)?ifeq \(\$\(MAKECMDGOALS\),([\w-]+)\)")


def goals_of(text):
    m = GROUP_FILTER.match(text) or GROUP_EXACT.match(text)
    if not m:
        return None
    out = []
    for word in m.group(1).split():
        ref = re.fullmatch(r"\$\((\w+)\)", word)
        out += GOAL_VARS.get(ref.group(1), [word]) if ref else [word]
    return out


groups = []  # dicts: start, end, goals, body (list of (lineno, text))
stack = []  # frames: {"group": dict|None}


def in_group():
    return any(f["group"] for f in stack)


for no, text in enumerate(LINES, 1):
    if END.match(text):
        frame = stack.pop()
        if frame["group"]:
            frame["group"]["end"] = no
        continue
    if ELSE.match(text):
        frame = stack[-1]
        if frame["group"]:
            frame["group"]["end"] = no - 1
            frame["group"] = None
        goals = goals_of(text)
        if goals and not in_group():
            frame["group"] = {"start": no, "goals": goals, "body": []}
            groups.append(frame["group"])
        for f in stack:
            if f["group"] and f is not frame:
                f["group"]["body"].append((no, text))
        if frame["group"]:
            frame["group"]["body"].append((no, text))
        continue
    if OPEN.match(text):
        goals = goals_of(text)
        frame = {"group": None}
        if goals and not in_group():
            frame["group"] = {"start": no, "goals": goals, "body": []}
            groups.append(frame["group"])
        for f in stack:
            if f["group"]:
                f["group"]["body"].append((no, text))
        stack.append(frame)
        if frame["group"]:
            frame["group"]["body"].append((no, text))
        continue
    for f in stack:
        if f["group"]:
            f["group"]["body"].append((no, text))

# Recipes anywhere in the file: target -> scripts it runs.
RULE = re.compile(r"^([A-Za-z0-9_.%-][A-Za-z0-9_.% -]*?)\s*::?(?![=])(.*)$")
SCRIPT = re.compile(r"(?:\./)?scripts/[\w.-]+\.(?:py|sh)|python3 -m vpnd\b|\bterraform\b|\btofu\b|ansible-playbook")
recipe_scripts = defaultdict(set)
current = []
for text in LINES:
    if text.startswith("\t"):
        for target in current:
            recipe_scripts[target].update(s.removeprefix("./") for s in SCRIPT.findall(text))
        continue
    m = RULE.match(text)
    if m and not text.startswith(("#", ".PHONY", "export", "unexport", "override", " ")) and "=" not in m.group(1):
        current = m.group(1).split()
        for target in current:
            recipe_scripts[target].update(s.removeprefix("./") for s in SCRIPT.findall(m.group(2)))
    elif text.strip() and not text.startswith("#"):
        current = []


def words_after(prefix, body):
    out = []
    for _, text in body:
        if re.match(rf"^\s*{prefix}\s+[A-Z_]", text) and ":=" not in text and " = " not in text:
            out += text.split()[1:]
    return out


def describe(group):
    body = [t for _, t in group["body"]]
    joined = "\n".join(body)
    one = "words=1" if "$(words $(MAKECMDGOALS)),1" in joined else (
        "exact" if re.search(r"ifneq \(\$\(MAKECMDGOALS\),[\w-]+\)", joined) else "-")
    if group["goals"] == ["workspace-status"] and group["start"] == 3:
        one = "exact"
    origin_scan = re.findall(r"\$\(filter (command line(?: override)?),\$\(origin \$\(variable\)\)\)", joined)
    allowed = []
    for text in body:
        m = re.match(r"^(_\w*ALLOWED\w*)\s*[:+]?=\s*(.*)$", text)
        if m:
            allowed += [w for w in m.group(2).split() if w not in allowed]
    if origin_scan and allowed:
        cmd = f"allow-list ({origin_scan[0]}): " + " ".join(allowed)
    elif origin_scan:
        cmd = f"reject all ({origin_scan[0]})"
    else:
        cmd = "none"
    env_only = []
    cred_lists = {m.group(1): m.group(2).split() for m in re.finditer(r"^(_\w+_CREDENTIALS)\s*:=\s*(.*)$", joined, re.M)}
    for text in body:
        if "filter-out undefined environment" in text:
            env_only += re.findall(r"\$\(origin (\w+)\)", text)
            for name, members in cred_lists.items():
                if name in text:
                    env_only += members
    literal = []
    for dst, rhs in re.findall(r"^override (\w+) := (.+)$", joined, re.M):
        plain = re.fullmatch(r"\$\(value (\w+)\)", rhs)
        default = re.fullmatch(r"\$\(if \$\(filter file default undefined,\$\(origin (\w+)\)\),.*", rhs)
        if plain:
            src = plain.group(1)
            literal.append(src if src == dst else f"{src}->{dst}")
        elif default:
            literal.append(f"{default.group(1)}(default-or-literal)" + ("" if default.group(1) == dst else f"->{dst}"))
        elif "$(value " in rhs:
            literal.append(f"{dst}(derived)")
    unexported = words_after("unexport", group["body"])
    scripts = sorted({s for g in group["goals"] for s in recipe_scripts.get(g, ())})
    return {
        "lines": f"{group['start']}-{group['end']}",
        "goals": " ".join(group["goals"]),
        "one_goal": one,
        "command_line": cmd,
        "environment_only": " ".join(dict.fromkeys(env_only)) or "-",
        "literal_copies": " ".join(literal) or "-",
        "unexport": " ".join(dict.fromkeys(unexported)) or "-",
        "makeoverrides": "cleared" if "MAKEOVERRIDES :=" in joined else "kept",
        "literal_char_check": "yes" if "$(findstring $$," in joined else "no",
        "scripts": " ".join(scripts) or "-",
    }


rows = [describe(g) for g in groups]
mode = sys.argv[2] if len(sys.argv) > 2 else "table"
if mode == "table":
    cols = ["lines", "goals", "one_goal", "command_line", "environment_only", "literal_copies",
            "unexport", "makeoverrides", "literal_char_check", "scripts"]
    print("| " + " | ".join(cols) + " |")
    print("|" + "---|" * len(cols))
    for r in rows:
        print("| " + " | ".join(r[c].replace("|", "\\|") for c in cols) + " |")
elif mode == "summary":
    seen = defaultdict(list)
    for r in rows:
        for g in r["goals"].split():
            seen[g].append(r["lines"])
    print(f"lines={len(LINES)} groups={len(rows)} goals_in_groups={len(seen)}")
    print("goals in more than one group:")
    for g, where in seen.items():
        if len(where) > 1:
            print(f"  {g}: {', '.join(where)}")
    for key in ["one_goal", "makeoverrides", "literal_char_check"]:
        buckets = defaultdict(list)
        for r in rows:
            buckets[r[key]].append(r["lines"])
        print(f"{key}: " + "; ".join(f"{k}={len(v)} [{', '.join(v)}]" for k, v in buckets.items()))
    buckets = defaultdict(list)
    for r in rows:
        buckets[r["command_line"].split(":")[0]].append(r["lines"])
    print("command_line: " + "; ".join(f"{k}={len(v)} [{', '.join(v)}]" for k, v in buckets.items()))
    buckets = defaultdict(list)
    for r in rows:
        if r["environment_only"] != "-":
            buckets[r["environment_only"]].append(r["lines"])
    print("environment-only lists:")
    for k, v in buckets.items():
        print(f"  [{', '.join(v)}] {len(k.split())}: {k}")
    flags = defaultdict(list)
    for r in rows:
        u = r["unexport"].split()
        for f in ["MAKEFLAGS", "MFLAGS", "MAKEFILES", "GNUMAKEFLAGS"]:
            if f in u:
                flags[f].append(r["lines"])
    print("unexported Make control variables: " + "; ".join(f"{k}={len(v)}" for k, v in flags.items()))
    print("  MAKEFILES/GNUMAKEFLAGS only in: " + ", ".join(flags["MAKEFILES"]))
    print("copied to a renamed literal but the original is neither unexported nor in-place overridden:")
    for r in rows:
        unexported = set(r["unexport"].split())
        in_place = {c.split("(")[0] for c in r["literal_copies"].split() if "->" not in c}
        left = [c.split("->")[0] for c in r["literal_copies"].split()
                if "->" in c and "(" not in c.split("->")[0]
                and c.split("->")[0] not in unexported | in_place]
        if left and r["command_line"].startswith("none"):
            print(f"  {r['lines']} {r['goals']}: {' '.join(dict.fromkeys(left))}")
```

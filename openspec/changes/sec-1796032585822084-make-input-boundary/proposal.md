# Change: Declare Makefile caller-input rules once per goal group

Task ID: `SEC-1796032585822084`

## Why

The `Makefile` is the canonical operator surface, and it is also the first
security boundary for caller data. A command-line assignment `K=V` is a Make
variable: Make expands `V` when a makefile line refers to it, when Make exports
it to a recipe environment, and when a recipe contains `$(K)`. An expansion runs
`$(shell ...)` on the operator machine or the CI runner before a script can
validate the value.

At `e9e905c5` the file has 2388 lines, 219 rule targets and 86 conditionals on
`MAKECMDGOALS`. A script over the file (design.md, Appendix B) finds 46
goal-conditional blocks. 25 of them repeat the same boundary by hand: one goal
only, a command-line origin check, a literal copy with `$(value ...)`, an
`unexport` of the original and `MAKEOVERRIDES :=`. The file has 65 `$(origin`
references and 197 `override X := $(value Y)` copies. Three different
hand-written credential lists (7, 10 and 14 names) say which variables must come
from the environment.

The repetition is not consistent. The groups use two different origin filters;
12 of the 25 full boundary groups, and 24 blocks in all, copy caller input but
do not refuse undeclared command-line variables; only one group unexports `MAKEFILES` and `GNUMAKEFLAGS`, and only four
groups refuse `$` and quote characters. Each new operator verb or credential
needs a new hand-written branch, and a missed branch is unvalidated Make input
in front of a command that can hold cloud credentials.

The inventory found one confirmed defect of this kind. `emit-incy`,
`emit-incy-config`, `emit-qr` and the twelve `observability-*` operator goals
copy caller values to `*_LITERAL` variables but leave the original variable
exported. In a scratch copy of the `Makefile` with stub scripts,
`make emit-incy CLIENT='$(shell touch MARKER)' OUTPUT=x` creates `MARKER`.
The same probe against `emit-xray`, which unexports the original, does not.

## What Changes

- Every goal that accepts caller data gets one declaration: its accepted
  command-line inputs, its goal arity, and whether it runs a credentialed
  program. One shared implementation applies the boundary from the declaration.
- BREAKING (operator command line): a declared goal refuses every command-line
  variable that its declaration does not list. Today 24 blocks that copy
  caller input accept any extra assignment. The owner decides the exact lists (design.md, Q2).
- Credential variables come from one shared list. A credentialed goal refuses a
  non-environment origin for every name on the list.
- Every declared goal unexports the same Make control variables and clears
  `MAKEOVERRIDES`.
- A credential-free unit test derives the goal-group inventory from the
  `Makefile` and fails when a group handles caller input outside its
  declaration.
- The export defect in `emit-incy`, `emit-incy-config`, `emit-qr` and the
  `observability-*` goals is closed with marker regression tests.
- Unchanged: invocation stays `make <goal> K=V`; `make help`,
  `docs/reference/make-targets.md`, `vpnd` Make argument words and CI callers
  stay as they are; valid invocations give the target scripts the same argv.

This change is a proposal. Design.md compares two designs and lists the
decisions that the owner must make before any step in tasks.md starts.

## Capabilities

### New Capabilities

- `security/make-operator-input-boundary`: one declared, uniformly applied
  boundary for caller data that enters the `Makefile`, and a drift check that
  keeps the declaration and the file in agreement.

### Modified Capabilities

- None. `vpnd/make-interface` (`REQ-MAKE-KV-CHARSET`) keeps its per-key
  allowlist in `vpnd`; this change does not move it.

## Impact

- Layers: operator surface only (`Makefile`, the scripts that its recipes run,
  `tests/unit`). No Terraform root, Ansible role, cloud-init template, secrets
  schema or rendered deployment input changes.
- Callers: the operator shell, `vpnd` (`vpnd/src/vpnd/runner/make.py`), the
  internal controllers that spawn `make` with values from private manifests
  (`scripts/device_lifecycle_io.py`, `scripts/device_migration_io.py`,
  `scripts/recovery_runtime.py`, `scripts/fleet-maintenance.py`,
  `scripts/ci-real-deploy.py`), and CI jobs that run credential-free goals.
- Make versions: the macOS operator machine runs GNU Make 3.81; CI runs the
  `tests/unit` Make tests on Ubuntu only. The shared implementation must work on
  both, and 3.81 coverage comes from operator-local runs.
- Related work: `SCR-1792057680449496` (backlog) covers the exact-node verbs'
  remaining expanded variables; the declaration in this change is the place
  where that task's inputs would be listed.

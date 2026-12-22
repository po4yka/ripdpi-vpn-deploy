# ci-dependency-selection Specification

Covers: `scripts/select-ci-checks.py`, `scripts/notify-main-ci.cjs`, `.github/workflows/ci.yml`, `.github/workflows/vpnd-macos.yml`

## Purpose
Schedule every affected CI consumer while preserving fail-closed protected-main admission.
## Requirements
### Requirement: REQ-CI-SELECT — Complete dependency selection

The planner MUST select transitive consumers of every changed PR path, including
original rename/deletion paths, embedded documentation and shared dependencies.
The PR plan MUST name each selected slow check that it defers. A change to a
portable unit test alone MUST NOT select unrelated native groups.

#### Scenario: Complete PR history

- **WHEN** a PR contains several commits and its base advances independently
- **THEN** selection covers the entire base-to-merge diff and excludes base-only edits.

#### Scenario: Embedded documentation

- **WHEN** Rust-embedded documentation changes
- **THEN** all Rust consumers run together with baseline checks.

### Requirement: REQ-CI-FALLBACK — Conservative execution

The planner MUST select all consumer groups, including the three native groups,
for manual runs, unknown paths, empty diffs and unavailable or invalid Git history.
A main push MUST run the unconditional checks and every group that the changes
since the last successful main run select. It MUST run the full graph when no such
run is known. It can omit a group only when a successful PR run on the identical
tree, tested against `main`, has complete successful results for that group. A
repeated main run MUST run the full graph. A PR can merge behind `main`;
its tree then differs, so main repeats every affected group. The image scan
follows REQ-CI-IMAGE-SCAN instead of these rules. Baseline lint,
security checks, task contracts, validators and all pytest shards MUST always run.

#### Scenario: Uncertain history

- **WHEN** the base cannot be resolved as an ancestor of the tested merge
- **THEN** all checks are selected without guessing a smaller range.

#### Scenario: Changes that pass alone and break together

- **WHEN** a PR merges behind `main` after another PR
- **THEN** the main run executes every group that either change selects
- Test: `tests/unit/test_ci_dependency_selection.py::test_changes_that_pass_alone_are_tested_together_on_main`

### Requirement: REQ-CI-IMAGE-SCAN — Image scans follow image inputs

The planner MUST select the image scan when a PR changes an image input: a path
under `images/`, a file that the image inventory reads, the scan workflow, the
inventory script or the Trivy ignore file. It MUST also select the scan when the
changed paths of a PR cannot be determined. No other change, full-CI fallback,
manual run or main push without a reusable PR run may select it. A selected scan
MUST stay blocking and MUST cover the complete inventory.

#### Scenario: Image input changes

- **WHEN** a PR changes an image input, alone or together with an unknown path
- **THEN** the image scan is selected and a finding fails the aggregate gate.

#### Scenario: New advisory for an unchanged image

- **WHEN** a PR without an image input, or a main push in full CI, runs after a new advisory
- **THEN** the image scan is skipped as planned, and the daily security scan reports the finding.

### Requirement: REQ-CI-AFTER-MERGE — Slow checks run on main

A PR MUST NOT wait for the native and Molecule checks. The main run after
the merge MUST run each of them that the changes select. A failed, cancelled or
replaced main run MUST NOT lose them: the next push repeats them until a complete
main run succeeds, also when only an earlier full run selected the check. A
finished main run of the newest commit that does not succeed MUST open one
owner-assigned issue, and only a successful run of the newest commit closes it.
A pending run that a newer one replaces opens no issue: the newer run reports.

#### Scenario: Unrelated merge after a failure

- **WHEN** a documentation change merges after a role change whose main run failed
- **THEN** the new main run repeats the Molecule and native checks
- Test: `tests/unit/test_ci_dependency_selection.py::test_an_unverified_merge_hands_its_slow_checks_to_the_next_push`

#### Scenario: No verified main commit is known

- **WHEN** no earlier main commit has a successful complete run
- **THEN** the main push runs the full graph.

### Requirement: REQ-CI-MACOS — macOS checks run in their own workflow

The macOS vpnd checks MUST run daily and after a merge that changes vpnd or its
installer. They MUST NOT delay the main run or a deployment. A started run on
main that does not succeed MUST open one owner-assigned issue of its own, also
while a newer run waits, and a later successful run closes it. A repeated old
run MUST NOT change the issue after a newer run finished.

#### Scenario: Unrelated merge during a macOS run

- **WHEN** a macOS run fails after an unrelated merge moved main
- **THEN** the run still opens its issue, because no newer macOS run has finished
- Test: `tests/unit/test_verified_source.py::test_macos_lane_keeps_its_own_issue_and_follows_its_newest_run`

### Requirement: REQ-CI-GATE — Strict admission

The aggregate gate MUST require success from every selected group and permit
only explicitly unselected groups to be skipped. It MUST reject planner failure,
malformed or partial plans/results, cancelled checks and unexpected skips.

#### Scenario: Selected job skipped

- **WHEN** a selected check is skipped or cancelled
- **THEN** the aggregate gate fails and protected main cannot admit the PR.

#### Scenario: Valid selective run

- **WHEN** all selected groups succeed and only unselected groups skip
- **THEN** the aggregate gate succeeds.

### Requirement: REQ-CI-PROTECTION — Verified protection migration

Required contexts MUST become the planner, aggregate gate and unconditional
checks only after a full hosted run succeeds. Existing app bindings and unrelated
protection settings MUST remain intact. A branch can be behind `main` when it merges. Delivery MUST include
observed selective CI and full CI on the exact main revision.

#### Scenario: Context migration

- **WHEN** required contexts are migrated
- **THEN** readback matches the canonical context set and preserved settings.

#### Scenario: Rollback

- **WHEN** dependency scheduling is reverted
- **THEN** restore unconditional scheduling and the preceding required context
  set together after a successful full run; never disable admission protection.

#### Scenario: Compatibility boundary

- **WHEN** this CI-only change is delivered
- **THEN** deployed infrastructure, secrets and public CLI contracts are unchanged,
  while consumers of old required-check names must use the new canonical set.

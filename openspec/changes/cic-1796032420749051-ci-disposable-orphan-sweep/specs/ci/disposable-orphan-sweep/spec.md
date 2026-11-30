## Purpose

Remove disposable CI servers whose own run could not destroy them, without
any chance of selecting an operator staging node, a production node or a
server that a live run still owns.

## ADDED Requirements

### Requirement: REQ-ORPHAN-SWEEP-SCOPE — Only exact, expired CI servers are selected

The sweep MUST select a server only when its hostname is `vpn-<env>.ci.test`,
its labels are exactly `managed_by=terraform` and `env=<env>` with `<env>`
matching `ci-staging-` followed by 16 lowercase hexadecimal characters, its
attached storage is only the disks titled `<hostname>-root` and optionally
`<hostname>-ssh-seed`, and its provider creation time is at least four hours
in the past. Four hours is longer than the 120-minute disposable job limit
plus its 20-minute cleanup step.

#### Scenario: Fresh CI server

- **WHEN** a server carries the exact CI identity and was created less than
  four hours ago
- **THEN** the sweep keeps it and counts it as a fresh CI server

#### Scenario: Expired CI server

- **WHEN** a server carries the exact CI identity and was created four or more
  hours ago
- **THEN** the sweep selects it

#### Scenario: Server without the CI identity

- **WHEN** a server has neither a hostname ending in `.ci.test` nor a CI
  `env` label, for example a production node or an operator staging node named
  `vpn-ci-staging-<run>`
- **THEN** the sweep never selects it, whatever its age

### Requirement: REQ-ORPHAN-SWEEP-FAIL-CLOSED — Any doubt deletes nothing

The sweep MUST complete selection over every listing page before it deletes
anything, and MUST delete nothing and fail the job when a listing or detail
request fails, a response has an unexpected shape, the listing does not end
with a short page within the page limit, a creation time is not a positive
integer timestamp, or a server carries part of the CI identity without all of
it.

#### Scenario: Listing failure

- **WHEN** the provider returns an error for a server listing page
- **THEN** the sweep sends no stop or delete request and the job fails

#### Scenario: Partial CI identity

- **WHEN** a server has a `.ci.test` hostname or a CI `env` label but an extra
  label, a different hostname, an unexpected attached disk or an unparseable
  creation time
- **THEN** the sweep sends no stop or delete request and the job fails

### Requirement: REQ-ORPHAN-SWEEP-REMOVAL — Removal is confirmed and reported

In apply mode the sweep MUST hard-stop a started server, wait for the stopped
state, delete it with its attached disks, and confirm that the provider no
longer returns the server or any of those disks. It MUST report the removed and failed CI environment names
without server addresses or credentials, and MUST fail the job when any
selected server could not be removed. Without apply mode it MUST only list.

#### Scenario: Leftover cannot be removed

- **WHEN** the provider refuses to delete a selected server
- **THEN** the report names its CI environment under `failed` and the job
  fails with an error annotation

#### Scenario: Manual dry run

- **WHEN** an operator dispatches the workflow with `dry_run` left at `true`
- **THEN** the sweep lists the expired CI environments, shows a warning with
  their count, and sends no stop or delete request

### Requirement: REQ-ORPHAN-SWEEP-OPT-IN — Deletion is opt-in until verified

The sweep workflow MUST run in apply mode only when the variable
`CI_ORPHAN_SWEEP_APPLY` is exactly `true` and the run is not a dry-run
dispatch. Without that value, scheduled and dispatched runs MUST only list.
The owner sets the variable after reviewing one list-only run on the real
account.

#### Scenario: Scheduled run before the owner switch

- **WHEN** the schedule starts the sweep and `CI_ORPHAN_SWEEP_APPLY` is unset
  or not exactly `true`
- **THEN** the sweep runs without `--apply` and sends no stop or delete
  request

#### Scenario: Scheduled run after the owner switch

- **WHEN** the schedule starts the sweep and `CI_ORPHAN_SWEEP_APPLY` is `true`
- **THEN** the sweep runs with `--apply`

#### Scenario: Dry-run dispatch with the switch on

- **WHEN** an operator dispatches with `dry_run` `true` and the switch is on
- **THEN** the sweep only lists

### Requirement: REQ-ORPHAN-SWEEP-GATE — Same gate and credential scope as the disposable deploy

The sweep workflow MUST run in the protected `ci-real-deploy` environment,
receive only `UPCLOUD_TOKEN` through step `env:`, declare `contents: read` as
its only permission, start only from `schedule` or `workflow_dispatch`, use
SHA-pinned actions and never run two sweeps at the same time.

#### Scenario: Scheduled run

- **WHEN** the daily schedule starts the sweep
- **THEN** it waits for the `ci-real-deploy` required reviewer before any step
  runs, like every credentialed job

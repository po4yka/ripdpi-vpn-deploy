# ci/credentialed-deploy-gating Specification

Covers: `scripts/check-ci-deploy-gate.py`, `.github/workflows/ci-disposable-deploy.yml`, `.github/workflows/ci-disposable-orphan-sweep.yml`, `.github/workflows/real-vps-deploy.yml`, `.github/workflows/real-vps-deploy-freshness.yml`, `.github/workflows/transport-reachability-matrix.yml`, `scripts/check-live-deploy-freshness.cjs`

## Purpose
Define the approval and secret-handling contract for every repository-owned
workflow job that runs with cloud-provider credentials or CI key material, so
that a label or dispatch event alone can never reach that material, and a
schedule reaches it unattended only from `main` after the owner opts in.
## Requirements
### Requirement: REQ-DEPLOY-GATE — Credentialed jobs require an approved deployment

Every workflow job whose environment carries cloud-provider credentials or CI
key material MUST reference a protected GitHub Environment, and the referenced
environment MUST exist with a required-reviewer protection rule in repository
settings. The only exception is `ci-real-deploy-scheduled`: only `schedule`
events MAY select it, only after the owner opts in, and its deployment branch
policy MUST allow exactly the branch `main`.

#### Scenario: Label-triggered credentialed run

- **WHEN** a contributor adds the `ci-real-deploy` label to a pull request
- **THEN** the deployment jobs remain waiting until a required reviewer
  approves the deployment on the `ci-real-deploy` environment, and no step of
  the job executes before that approval

#### Scenario: Dispatched credentialed run

- **WHEN** a credentialed workflow starts from its `workflow_dispatch` trigger
- **THEN** the same environment approval is required before any step runs

#### Scenario: Scheduled run without the owner opt-in

- **WHEN** a scheduled deployment starts and `CI_REAL_DEPLOY_UNATTENDED` or
  `CI_ORPHAN_SWEEP_APPLY` is not exactly `true`, or a scheduled sweep starts
  and `CI_REAL_DEPLOY_UNATTENDED` is not exactly `true`
- **THEN** the run uses `ci-real-deploy` and needs its approval

#### Scenario: Scheduled run with the owner opt-in

- **WHEN** the variables that the scheduled job requires are exactly `true`
- **THEN** the job uses `ci-real-deploy-scheduled` and starts without approval

#### Scenario: Environment protection is absent

- **WHEN** the referenced environment does not exist or loses its
  required-reviewer rule in repository settings
- **THEN** `make check-ci-deploy-gate` fails and the gap must be remediated through the
  GitHub API before credentialed runs are trusted again

#### Scenario: Unattended environment is open to other refs

- **WHEN** `ci-real-deploy-scheduled` exists and its deployment policy is absent
  or allows anything except the branch `main`, or the environment is absent
  while `CI_REAL_DEPLOY_UNATTENDED` is `true`
- **THEN** `make check-ci-deploy-gate` fails

#### Scenario: Hosted protection cannot be inspected

- **WHEN** the GitHub API request fails, times out, or returns invalid data
- **THEN** the live gate verifier fails without claiming approval protection;
  offline workflow tests do not substitute for this hosted check

### Requirement: REQ-DEPLOY-GATE-SECRETS — No direct secret expansion into run blocks

Credentialed workflows MUST pass secret values to shell steps only through
step-level `env:` mapping consumed as quoted shell variables; direct
`${{ secrets.* }}` expansion inside `run:` text MUST NOT appear.

#### Scenario: Staging deploy key material

- **WHEN** a step writes the deploy SSH key or age identity to disk
- **THEN** the secret reaches the script through the step environment and the
  `run:` block contains no `${{ secrets.` interpolation

#### Scenario: New secret consumer is added

- **WHEN** a contributor adds a new step that consumes a secret in a
  credentialed workflow
- **THEN** the contract test fails unless the value flows through `env:`
  indirection

#### Scenario: Environment secret of the shared workflow

- **WHEN** a workflow calls `ci-disposable-deploy.yml`
- **THEN** it passes each secret that the called workflow declares by name and
  never uses `secrets: inherit`; an omitted name fails the run

### Requirement: REQ-DEPLOY-GATE-DEFENSE — Fork short-circuit retained

The label-triggered callers MUST start no credentialed job for a fork pull request. The fork refusal in the first step after checkout of the shared `ci-disposable-deploy.yml` MUST be preserved as defense in depth behind the environment gate.

#### Scenario: Fork pull request is labeled

- **WHEN** a fork PR receives the `ci-real-deploy` label and a reviewer
  approves its deployment
- **THEN** the caller starts no credentialed job; if a job starts, the fork short-circuit
  still fails it before credentials are exposed to any subsequent step

### Requirement: REQ-DEPLOY-SCHEDULE-UNBLOCKED — A waiting run does not hold the schedule

Scheduled deployments MUST NOT share a concurrency group with label or dispatch
deployments. A new scheduled deployment or sweep MUST replace the earlier
holder of its group. A label or dispatch deployment MUST NOT cancel a
deployment in progress, and a waiting daily sweep MUST NOT block a dispatched
sweep.

#### Scenario: The previous weekly run still waits for approval

- **WHEN** the next weekly run starts
- **THEN** it cancels the waiting run, which has executed no step, and takes its place

#### Scenario: A labelled run waits for approval

- **WHEN** the weekly run starts
- **THEN** it does not queue behind the labelled run

### Requirement: REQ-DEPLOY-FRESHNESS — Missing live evidence is visible

A daily check without provider credentials or a protected environment MUST fail
and keep one open owner-assigned issue when the last completed live deploy is
more than 10 days old. Evidence MUST be a successful scheduled or dispatched
default-branch run whose Debian 13 job completed the deploy step. The check
MUST close the issue only on such evidence.

#### Scenario: Run succeeded with a skipped deploy step

- **WHEN** a run reports success but did not execute the deploy step
- **THEN** it does not count as evidence

#### Scenario: Evidence returns

- **WHEN** a run completes the deploy step within the limit
- **THEN** the check passes and closes the open issue

#### Scenario: Run history cannot be read

- **WHEN** the GitHub API request fails or returns no valid completion time
- **THEN** the check fails and does not change the issue

# Change: Remove disposable CI servers that outlived their run

Task ID: `CIC-1796032420749051`

## Why

`ci-disposable-deploy.yml` creates one UpCloud server per run and keeps its
OpenTofu state in the hosted runner's `$RUNNER_TEMP`. Its own teardown and the
`--resume-cleanup` step both need that state. When the runner is lost, or a
second cancellation or the 20-minute step limit stops the resume step, the
state is gone and nothing removes the server. A paid server then stays alive
until a person sees it in the provider console.

## What Changes

- New scheduled workflow `ci-disposable-orphan-sweep.yml` (daily, plus manual
  dispatch whose `dry_run` input defaults to list-only). It runs in the
  protected `ci-real-deploy` environment with only `UPCLOUD_TOKEN` and
  `contents: read`. It deletes only after the owner sets
  `CI_ORPHAN_SWEEP_APPLY=true`; until then every run only lists.
- New script `scripts/ci-orphan-sweep.py` reads the provider API directly,
  selects only servers that carry the exact identity `scripts/ci-real-deploy.py`
  gives them and that are older than four hours, then stops and deletes each
  one with its attached root and SSH seed disks.
- Selection is fail-closed: any listing, detail, shape or creation-time error,
  or any server with part of the CI identity, deletes nothing and fails the job.
- The disposable CI deploy how-to describes the sweep.

## Capabilities

### New Capabilities

- `ci/disposable-orphan-sweep`: exact, fail-closed removal of leftover
  disposable CI servers whose own run could not destroy them.

### Modified Capabilities

- None. `ci/credentialed-deploy-gating` already covers every credentialed job;
  its contract test now lists the new workflow.

## Impact

- CI: one new credentialed workflow; each scheduled run waits for the
  `ci-real-deploy` required reviewer, as every credentialed run does.
- Provider: deletes UpCloud servers and their attached disks in the account of
  the CI token. It never reads or changes OpenTofu state and never touches a
  server without the CI identity (operator staging, production).
- Not covered: a detached SSH seed disk from a partial apply without a server,
  and the Tailnet device of a lost run (its enrollment key expires by itself).

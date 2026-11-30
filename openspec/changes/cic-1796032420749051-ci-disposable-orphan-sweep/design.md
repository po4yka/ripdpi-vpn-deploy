## Context

`scripts/ci-real-deploy.py` names each run `ci-staging-<16 hex>` and its
server `vpn-<env>.ci.test`. The UpCloud root labels the server with exactly
`managed_by=terraform` and `env=<env>` (the CI tfvars set no extra `labels`)
and titles its disks `<hostname>-root` and `<hostname>-ssh-seed`. The run's
OpenTofu state lives in an encrypted local backend under `$RUNNER_TEMP`, so
the canonical `staging-destroy` path (which needs that state) cannot run once
the runner is gone. Operator staging also uses `ci-staging-<run>` names, but
its hosts never use the `.ci.test` domain.

## Goals / Non-Goals

- Goal: remove a leftover CI server and its two disks without any state.
- Goal: never select a server that is not provably a dead CI run's server.
- Non-goal: detached seed disks without a server, Tailnet devices, or any
  operator staging or production resource.
- Non-goal: a cost cap or an alert channel beyond the failed job.

## Decisions

- Identity is the exact triple (hostname, full label set, attached disk
  titles) from `ci-real-deploy.py` and the UpCloud root. A server with a
  `.ci.test` hostname or a CI `env` label that misses any part of the triple
  stops the whole sweep: a partial match means the identity contract changed
  and a person must look.
- Liveness comes from age, not from run metadata. The disposable job is capped
  at 120 minutes and its resume step at 20; a server older than four hours
  cannot belong to a live run. Rejected: one concurrency group shared with the
  deploy, because the deploy's groups are per distro and profile and one
  global group would serialize independent deploys. The sweep has its own
  group so that two sweeps never overlap.
- Creation time comes from server details and is validated by the existing
  `staging-cleanup-guard.py` `_authenticated_server_created`; credentials come
  from its `_provider_authorization`. The sweep imports that module the way
  `bootstrap-tailnet.py` does.
- The sweep has its own request allowlist (list page, details, stop, delete
  with `storages=1&backups=delete`). The guard's request helper allows no
  query string and no server deletion, and widening it would weaken the
  guard's own contract.
- Delete uses `DELETE /1.3/server/{uuid}?storages=1&backups=delete` after a
  hard stop, then requires a 404 for the server and for each disk recorded at
  selection. Rejected: per-disk deletes after the server delete; the provider
  deletes attached disks in the same call, and the disk titles were already
  checked.
- `tests/unit/test_ci_orphan_sweep.py` reads the deploy job and step timeouts
  and requires the minimum age to exceed their sum, so a longer deploy limit
  cannot silently let the sweep reach a live run.
- Pagination uses `limit=100` and stops only on a short page, with a 50-page
  cap and a duplicate-UUID check. The provider documents no total field.
- Deletion is opt-in. A run passes `--apply` only when `vars.CI_ORPHAN_SWEEP_APPLY`
  is exactly `true` and the run is not a dry-run dispatch; it reaches the
  shell through step `env:`. Until the owner has reviewed one list-only run on
  the real account, the first contact with the provider can never delete.
  Rejected: a schedule that always applies, because the API shapes are checked
  only against documentation. Manual dispatch defaults to `dry_run: true`, and
  a list-only run with expired servers emits a warning annotation.

## Contracts and ownership

- New: `.github/workflows/ci-disposable-orphan-sweep.yml`,
  `scripts/ci-orphan-sweep.py`, `tests/unit/test_ci_orphan_sweep.py`.
- Changed: `tests/unit/test_credentialed_deploy_gate_contract.py` lists the
  new workflow; `docs/how-to/ci-real-deploy.md` describes the sweep.
- Read-only reuse: `scripts/staging-cleanup-guard.py`.
- Secret: `UPCLOUD_TOKEN` of the `ci-real-deploy` environment, no new secret.

## Risks / Trade-offs

- Each scheduled run waits for the environment's required reviewer → a daily
  approval request is the visible signal; an unapproved run removes nothing.
- An operator staging host named with the CI domain or a 16-hex `env` would
  stop the sweep → fail-closed by design; the job error names the cause.
- A CI server deleted by its own run between listing and details makes the
  details read fail → the sweep fails without deleting; the next run retries.
- The provider API shape is checked against its documentation, not against a
  live call from this change → the first approved dispatch with `dry_run`
  is the live check.

## Migration Plan

Forward: merge, approve one manual dispatch with `dry_run: true`, read its
report, then set `CI_ORPHAN_SWEEP_APPLY=true`. Rollback: delete the variable
to stop deletion, or disable the workflow; nothing else depends on it. No
state, secret or Terraform change.

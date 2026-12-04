## Context

The role renders the bootstrap payload under `subscription.subscription_dir`. `subscription.bootstrap_dir` defaults to an empty string and has no reader.

## Goals / Non-Goals

- Goal: a stale inventory fails loudly instead of being silently ignored.
- Non-goal: moving the bootstrap payload or changing `subscription_dir`.

## Decisions

- Refuse with `ansible.builtin.assert` at the top of `tasks/enable.yml`, beside the existing input assertions. Rejected: a warning, because a warning in a long deploy log is as easy to miss as the ignored value.
- The assert treats an absent key and an empty string as acceptable, so inventories that never set it are unaffected.

## Contracts and ownership

- `ansible/roles/subscription-host/defaults/main.yml`, `ansible/roles/subscription-host/tasks/enable.yml`, the role notes and its tests. One writer.

## Risks / Trade-offs

- An operator inventory that sets the key starts to fail -> the refusal names the replacement setting, and the fix is to delete one line.

## Migration Plan

Forward only. Rollback reverts the change.

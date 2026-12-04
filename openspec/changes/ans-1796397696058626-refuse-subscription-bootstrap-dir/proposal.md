# Change: Remove the ignored subscription bootstrap directory setting

Task ID: `ANS-1796397696058626`

## Why

The subscription-host role default `subscription.bootstrap_dir` is kept only for backward compatibility. Nothing in the role, the scripts or `vpnd` reads it. An operator who sets it believes it chooses where the bootstrap payload lives; the value is ignored without a signal.

## What Changes

- Delete `bootstrap_dir` from `ansible/roles/subscription-host/defaults/main.yml`.
- Refuse a non-empty `subscription.bootstrap_dir` at role entry, before any host change, with a message that points at `subscription.subscription_dir`.

## Capabilities

### New Capabilities

- `ansible/subscription-retired-settings`: a retired subscription setting is refused instead of ignored.

### Modified Capabilities

- None.

## Impact

- Ansible: `ansible/roles/subscription-host/defaults/main.yml`, `ansible/roles/subscription-host/tasks/enable.yml`, the role notes.
- Operators: an inventory that still sets the key fails with a named refusal and must drop it.

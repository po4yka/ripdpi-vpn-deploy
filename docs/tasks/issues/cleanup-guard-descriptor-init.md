---
id: SCR-1796397595121772
title: Replace unbound-name handlers in the staging cleanup scripts
kind: chore
status: backlog
area: scripts
priority: low
risk: standard
owner: unassigned
parent: null
blocked_by: []
spec_mode: not-required
openspec_change: null
created: 2026-12-04
updated: 2026-12-04
spec_reason: mechanical-refactor
related_tasks: []
---

## Goal

`_private_parent` in `scripts/vultr-staging-cleanup-guard.py` closes `fd` in its error path and catches `UnboundLocalError` for the case where opening the filesystem anchor failed before `fd` was bound. `scripts/observability-staging-cleanup.py` does the same with `contextlib.suppress(UnboundLocalError, OSError)` around `os.close(descriptor)`. Using a `NameError` subclass as control flow hides real bugs: a renamed variable would be silently swallowed. Both initialise the descriptor before the `try` and close it only when it was opened.

## Acceptance criteria

1. Both functions initialise the descriptor (`-1`) before the `try` and close it only when it is non-negative; `git grep UnboundLocalError -- scripts` finds nothing.
2. Behaviour is unchanged: the existing tests in `tests/unit/test_vultr_staging_cleanup_guard.py` and the observability cleanup tests pass.
3. A regression test makes the anchor open fail and asserts the categorical `GuardError` with no stray `os.close` call, and one makes a later step fail and asserts the opened descriptor is closed.

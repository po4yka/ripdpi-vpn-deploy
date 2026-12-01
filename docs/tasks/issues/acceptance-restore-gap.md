---
id: MON-1796135791009465
title: Refuse silent no-op restores in the staging observability acceptance
kind: bug
status: review
area: monitoring
priority: high
risk: standard
owner: primary
parent: null
blocked_by: []
spec_mode: not-required
openspec_change: null
created: 2026-12-01
updated: 2026-12-01
spec_reason: regression-tested-single-module
related_tasks: []
---

## Goal

`scripts/observability-staging-acceptance.py` declares a restore action for
every row in `STEP_RESTORES`, but `_default_restore` had no branch for
`canary-sender-rotation`, `primary-bot-rotation`, `secondary-bot-rotation` and
`control-plane-rollback`. A failed row of these four returned from the restorer
without a call, and the journal released the row as restored. A failed restore
of any row also released the row, so the next invocation ran the row again on
a node that was not restored.

After the fix, a declared restore is never recorded as done when nothing was
restored.

The OpenSpec waiver is `regression-tested-single-module`: the change is in one
script and makes it conform to the archived contract of
`staging-observability-telegram-acceptance` ("restore failure ... aborts later
rows"; agent and dead-man have no operator rollback).

## Acceptance criteria

- `valid-candidate-activation` and `control-plane-rollback` restore the
  last-known-good control-plane generation through the same conditional
  operator rollback as `invalid-candidate-refusal`, so a repeated restore does
  not meet the operator's retained-generation refusal.
- A restore failure on the interrupted-row path reports
  `bounded restore failed`, not a traceback.
- The three rotation rows, and any future row without a restorer branch, stop
  with `<row>: no automatic restore; node needs manual restore`.
- A failed restore keeps the row current in the journal, so every later
  invocation restores it again before any later row.
- Unit tests reproduce the gap through `advance()` and walk every declared
  restore action.

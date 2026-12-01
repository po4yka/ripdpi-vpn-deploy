---
id: SCR-1796125575003492
title: Split the staging acceptance default executor by step
kind: chore
status: review
area: scripts
priority: low
risk: standard
owner: primary
parent: null
blocked_by: []
spec_mode: not-required
openspec_change: null
created: 2026-12-01
updated: 2026-12-01
spec_reason: mechanical-refactor
related_tasks: []
status_detail: Source-only refactor; trace, interrupt and script tests pass locally; awaiting PR checks.
---

## Goal

`_default_execute` in `scripts/observability-staging-acceptance.py` ran all
20 forward acceptance steps in one 486-line `if`/`elif` chain. Give each step
its own function and make `_default_execute` a table lookup, with no change to
the external calls, their order and timeouts, the error messages or the owned
cleanup on failure and interrupt.

## Acceptance criteria

- Each step runs in its own `_execute_<step>` function; shared checks
  (metrics freshness, deadman evidence, queue and generation reads) are small
  helpers in the same file. No new module, class or configuration.
- A test records the ordered external calls (remote role, program, arguments
  and timeout; operator, Hetzner, token and sleep calls) of every step and
  compares them with a literal trace recorded from the old function. It passes
  before and after the split.
- A test interrupts the steps that own a `finally` cleanup and checks that the
  cleanup call still runs, and that deadman-lifecycle still has none.
- The script tests and `make python-lint` pass. No live acceptance runs.

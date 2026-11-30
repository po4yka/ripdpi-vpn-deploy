---
id: SCR-1796032247444463
title: Package operator scripts and share safe file and HTTP primitives
kind: chore
status: backlog
area: scripts
priority: medium
risk: standard
owner: unassigned
parent: null
blocked_by: []
spec_mode: required
openspec_change: scr-1796032247444463-package-operator-scripts-safe-io
created: 2026-11-30
updated: 2026-11-30
related_tasks: []
---

## Goal

Operator libraries in `scripts/` are imported by name from one package, and
operator code has one shared implementation of private atomic writes, JSON
duplicate-key refusal and redirect refusal. Every entry-point path, Make
target, option, output and exit code stays the same.

Execution: the plan is in the linked OpenSpec change. Implementation waits for
the owner's answers to the questions in its `design.md` (package name, layout,
scope of library moves, node code, safety floor, test-loader migration).

## Acceptance criteria

- The owner has answered the questions in `design.md`, and the change records
  the answers before the first implementation step.
- Every operator copy of a write helper, duplicate-key guard or redirect
  handler that the plan selects uses the shared module, and its tests observe
  the published file or the refusal.
- No entry-point path in the change's `inventory.md` changes, and no
  node-copied file imports the package.
- Each step passes its named checks and `make check` before handoff.

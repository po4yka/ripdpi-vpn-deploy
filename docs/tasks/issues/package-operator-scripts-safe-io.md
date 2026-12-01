---
id: SCR-1796032247444463
title: Package operator scripts and share safe file and HTTP primitives
kind: chore
status: doing
area: scripts
priority: medium
risk: standard
owner: Operator scripts
parent: null
blocked_by: []
spec_mode: required
openspec_change: scr-1796032247444463-package-operator-scripts-safe-io
created: 2026-11-30
updated: 2026-12-01
related_tasks: []
---

## Goal

New operator library code in `scripts/` is imported by name from one package,
and operator code has one shared implementation of private atomic writes, JSON
duplicate-key refusal and redirect refusal. Every entry-point path, Make
target, option, output and exit code stays the same.

Execution: the plan is in the linked OpenSpec change. The owner delegated the
open questions; `design.md` records the decisions (section "Decisions on the
open questions"), and implementation starts with the first step.

## Acceptance criteria

- Every operator copy of a write helper, duplicate-key guard or redirect
  handler that the plan selects uses the shared module, and its tests observe
  the published file or the refusal.
- No entry-point path in the change's `inventory.md` changes, and no
  node-copied file imports the package.
- Each step passes its named checks and `make check` before handoff.

---
id: SEC-1796032585822084
title: Declare Makefile caller-input rules once per goal group
kind: chore
status: backlog
area: security
priority: medium
risk: high
owner: primary
parent: null
blocked_by: []
spec_mode: required
openspec_change: sec-1796032585822084-make-input-boundary
created: 2026-11-30
updated: 2026-11-30
related_tasks: ["SCR-1792057680449496"]
---

## Goal

Every Makefile goal that accepts caller data has one declaration of its accepted inputs, goal arity and credential use, and one shared implementation applies the boundary from it: undeclared command-line variables are refused, declared values reach the target program as literal data, credentials come only from the environment through one shared list, and Make control variables are cleared uniformly. A drift test fails CI when a goal group handles caller input outside the declaration. Today 25 hand-written blocks repeat this pattern with different rules, and four goal families leave a copied original exported, so `$(shell ...)` in their inputs runs on the operator machine. The OpenSpec change compares the designs and lists the decisions that the owner makes before execution starts.

## Acceptance criteria

- The owner has answered the design questions in the change's design.md, and the change records the answers before the first execution step starts.
- `tests/unit/test_make_input_boundary.py` derives the goal-group inventory from the Makefile and fails on a hand-written boundary block, a declaration mismatch, or a credential origin check outside the shared list.
- Hostile spellings (`$(shell touch MARKER)`, `$$(touch MARKER)`, a quote followed by `; touch MARKER`, a backtick) in every declared input never create the marker, and recording stubs receive the exact values.
- Every existing Make boundary test in `tests/unit` passes unchanged for valid invocations; `make help` and `docs/reference/make-targets.md` show no unplanned change.
- `make test-unit`, `make docs-check` and `make task-check` pass.

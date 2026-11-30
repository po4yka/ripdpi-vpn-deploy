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

Every Makefile goal that accepts caller data has one declaration of its accepted inputs, goal arity and credential set, and one shared Make macro applies the boundary from it: undeclared command-line variables are refused, declared values reach the target program as literal data, values with `$`, quotes or backticks are refused in every group, each goal's credentials come only from the environment, Make control variables are cleared uniformly, and GNU Make 4.x from `mise.toml` is required. A drift test fails CI when a goal group handles caller input outside the declaration. Today 25 hand-written blocks repeat this pattern with different rules, and four goal families leave a copied original exported, so `$(shell ...)` in their inputs runs on the operator machine. The OpenSpec change compares the designs and records the owner's decisions (Design A; export fix as step 2; per-goal credential sets; uniform character refusal; GNU Make 4.x floor).

## Acceptance criteria

- `tests/unit/test_make_input_boundary.py` derives the goal-group inventory from the Makefile and fails on a hand-written boundary block, a declaration mismatch, a credential origin check outside the goal's credential set, or a credential name that is also a declared input.
- Hostile spellings (`$(shell touch MARKER)`, `$$(touch MARKER)`, a quote followed by `; touch MARKER`, a backtick) in every declared input never create the marker; migrated goals refuse them before the target program starts.
- The Makefile refuses GNU Make older than 4.x, and `mise.toml` pins the GNU Make 4.x release that operators, hooks and `vpnd` use.
- Every existing Make boundary test in `tests/unit` passes unchanged for valid invocations; `make help` and `docs/reference/make-targets.md` show no unplanned change.
- `make test-unit`, `make docs-check` and `make task-check` pass.

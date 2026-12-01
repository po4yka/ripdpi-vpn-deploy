---
id: VPD-1796125571763781
title: Retire the vpnd Rust test-transfer gate
kind: chore
status: review
area: vpnd
priority: low
risk: standard
owner: primary
parent: null
blocked_by: []
spec_mode: required
openspec_change: vpd-1796125571763781-retire-the-vpnd-rust-test-transfer-gate
created: 2026-12-01
updated: 2026-12-01
related_tasks: []
---

## Goal

The Rust-to-Python test-transfer gate of `vpnd` is gone: no manifest, baseline
inventory, `# Rust test:` annotations, checker, `vpnd-parity-check` target, CI
step or agent rule remains, and `make vpnd-test` still fails on a skipped case.

## Acceptance criteria

- `git grep` finds no `vpnd-parity-check`, `test-transfer`, `test-inventory` or
  `# Rust test:` outside archived changes, task history, `CHANGELOG.md`, the
  linked change itself and the frozen `scripts/` inventory snapshot of
  `scr-1796032247444463-package-operator-scripts-safe-io`.
- The linked change removes REQ-PYDELIVERY-TESTS and adds REQ-PYDELIVERY-SUITE,
  which keeps its no-skip, property, snapshot, mutation and platform rules.
- `make vpnd-test vpnd-lint`, `make docs-check` and the Make, CI and agent
  instruction contract tests pass.

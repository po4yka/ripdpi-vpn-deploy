---
id: CIC-1796396495469422
title: Derive the expected vpnd package copies from the build matrix
kind: chore
status: backlog
area: ci
priority: low
risk: standard
owner: unassigned
parent: null
blocked_by: []
spec_mode: not-required
openspec_change: null
created: 2026-12-04
updated: 2026-12-04
spec_reason: tooling-only
related_tasks: []
---

## Goal

The publish job of `.github/workflows/release-vpnd.yml` requires exactly 4 copies of each Python package, a number duplicated from the four-entry build matrix and kept in sync only by a comment; the release file list repeats the four targets as well. Adding or removing a build runner breaks publication, and if both drift together the check could accept fewer copies than runners. The expected count comes from the build matrix itself.

## Acceptance criteria

1. The runner list is defined once (for example a job output holding the matrix JSON, used by `strategy.matrix` through `fromJSON`), and the publish job derives the expected copy count from it.
2. The publish step still refuses when any runner's package copy is missing or differs in bytes.
3. A workflow contract test in `tests/unit/` (beside `tests/unit/test_release_chain.py`) fails when the expected count is a literal or does not follow the matrix.

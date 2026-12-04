---
id: CIC-1796396483184479
title: Replace the dead drift section match with one commit parser
kind: bug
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

The drift-since-tag step in `.github/workflows/drift.yml` guards its commit parser with `grep -qP '^\[1/3\].*\n.*\(none\)'`. grep matches one line at a time, so that pattern never matches, the negated test is always true, and the branch reduces to "the output contains `[1/3]`". Drift detection also depends on scraping the human-readable section headers of `scripts/drift-since-tag.sh`. The workflow computes the commit list with one parser (or a machine-readable output of the script) and no dead condition.

## Acceptance criteria

1. The `grep -P` clause and its if/else are gone; one parser (the awk section parser, or a new count or JSON output of `scripts/drift-since-tag.sh --repo-only`) produces the commit list.
2. `has_drift` is true for a non-zero exit or at least one drift commit, and false for a clean report whose first section shows `(none)`.
3. A regression test runs the workflow's parsing commands (or the script's machine-readable mode) on recorded no-tag (exit 2), clean and drifted outputs and asserts `has_drift` for each.

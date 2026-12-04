---
id: SCR-1796397528702836
title: Report a retained private root after failed staging preparation
kind: bug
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
spec_reason: regression-tested-single-module
related_tasks: []
---

## Goal

When `prepare()` in `scripts/prepare-observability-staging.py` fails, its cleanup of the partially created private root (`_remove_contents` and the `rmdir` of the bound root) swallows every `OSError` with a bare `pass`. The original error is re-raised, but the operator gets no signal that a partially populated private staging root, which can hold secret-bearing material, stayed on disk, and a retry then meets an existing root. A failed cleanup is reported with the original error.

## Acceptance criteria

1. The original exception is still raised unchanged in type and category.
2. When the cleanup fails, the exception carries a categorical note (for example through `add_note`) or the script prints one stderr line that names the retained root path; no file content is printed.
3. A regression test in `tests/unit/test_prepare_observability_staging.py` forces a preparation failure and a cleanup `OSError` and asserts both the original error and the retained-root notice; it fails on the current code.

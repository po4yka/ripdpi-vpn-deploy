---
id: SCR-1796396509542692
title: Fail the block-checker baseline job on wrapper errors
kind: bug
status: backlog
area: scripts
priority: medium
risk: standard
owner: unassigned
parent: null
blocked_by: []
spec_mode: not-required
openspec_change: null
created: 2026-12-04
updated: 2026-12-04
spec_reason: tooling-only
related_tasks: [SCR-1796397546637127, SCR-1796397953358001]
---

## Goal

The baseline workflow `.github/workflows/rkn-block-checker-baseline.yml` runs `scripts/run-rkn-block-checker.sh ... || true`, which discards every non-zero exit. A verdict shift (the expected non-zero case) and real failures — a usage error (exit 2), a missing tool or URL set (exit 1), a jq contract failure on malformed tool JSON — all end as a green job; only the artifact upload notices a run that wrote nothing. The wrapper gives a verdict shift its own exit code, and the workflow accepts only that code.

## Acceptance criteria

1. `scripts/run-rkn-block-checker.sh` exits 0 without shifts, with one dedicated documented code when verdicts shifted, and with a different non-zero code for every error.
2. The workflow step accepts exit 0 and the shift code and fails the job on any other status; `|| true` is gone.
3. A regression test runs the wrapper with a stub tool in `tests/stubs/bin/` and asserts the exit code for no shift, a shift, a usage error, a missing URL set and malformed tool JSON.
4. `scripts/transport-reachability-matrix.sh`, which also calls the wrapper, handles the shift code the same way.

---
id: SCR-1796397546637127
title: Verify the block-checker wrapper against the pinned tool output
kind: chore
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
related_tasks: [SCR-1796396509542692, SCR-1796397953358001]
---

## Goal

`scripts/run-rkn-block-checker.sh` normalises the tool's JSON with `.verdicts // .verdict`, a shape that was assumed, not verified, and relies on a manual reminder to re-check it on each version bump. Its default version variable (0.5.0) already lags the hash-locked 0.6.0 pin of the same tool in `requirements.in`. The wrapper also starts one tool process per URL on the unverified guess that a batch mode may not exist, and discards each call's stderr (`2>/dev/null`) behind a synthetic `ERROR` verdict. The wrapper is checked against real output of the pinned release, its version default follows the pin, and a failed probe keeps a categorical reason.

## Acceptance criteria

1. A recorded `--json` output of the pinned 0.6.0 release is a test fixture, and a test runs the wrapper against a stub tool in `tests/stubs/bin/` that replays it; the `.verdict` fallback is removed if the real output never uses it.
2. The wrapper's default version is derived from `requirements.in` or equals it, and a test fails when the two pins differ.
3. Batch support in the pinned CLI is checked: the wrapper uses it if it exists, otherwise `docs/how-to/regression-baseline.md` records its verified absence.
4. A failing per-URL call records a categorical error reason in the report instead of discarding stderr; the report holds no raw tool output.

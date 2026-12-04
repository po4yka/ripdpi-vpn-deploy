---
id: SCR-1796397494511855
title: Report nginx template validation as unavailable when nginx is missing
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
related_tasks: [SCR-1796397505153544]
---

## Goal

`validate_nginx` in `scripts/check-templates-render.py` returns `None` (pass) when `nginx` is not on `PATH`, so every nginx site template passes with no signal on a host without nginx. `validate_xray` reports "unavailable" in the same situation. A broken nginx template can pass locally and the operator never learns that the check did not run. nginx validation reports itself as unavailable, and CI, where nginx is required, fails instead of skipping.

## Acceptance criteria

1. Without nginx, the check prints one summary naming the number of nginx templates whose validation was skipped.
2. When the check runs in CI (or under an explicit require flag), a missing nginx fails the check instead of skipping.
3. With nginx present, behaviour and output for valid and invalid templates are unchanged.
4. A regression test runs the check with a `PATH` that has no nginx and asserts the skip summary, and with the require setting asserts a non-zero exit; the test fails on the current code.

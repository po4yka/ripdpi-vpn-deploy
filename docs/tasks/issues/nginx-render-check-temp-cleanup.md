---
id: SCR-1796397505153544
title: Remove the nginx validation prefix directory after each template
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
spec_reason: tooling-only
related_tasks: [SCR-1796397494511855]
---

## Goal

`validate_nginx` in `scripts/check-templates-render.py` creates a `vpn-nginx-` prefix directory with `tempfile.mkdtemp` for each nginx template, with `logs/` and the nginx temp paths inside it, and its `finally` block removes only the `.conf` file. Every run leaks one directory per template in the temp directory. The prefix directory is removed after each template.

## Acceptance criteria

1. The nginx prefix is a `tempfile.TemporaryDirectory` (or is removed in `finally`), including when `nginx -t` fails or raises.
2. A regression test runs `validate_nginx` with a stub `nginx` on `PATH` and a private `TMPDIR` and asserts that no `vpn-nginx-` directory remains after a passing and after a failing template; the test fails on the current code.

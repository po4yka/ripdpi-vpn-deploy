---
id: MON-1796397578622220
title: Report engine and log cleanup failures in protocol liveness
kind: bug
status: backlog
area: monitoring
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

`scripts/vpn-protocol-liveness.py` swallows two kinds of cleanup failure. `stop_process` ignores `OSError` and `TimeoutExpired` from `terminate()`/`kill()` and `wait()`, so a sing-box, Xray or AWG engine that survives SIGKILL stays running; the `finally` path of `probe_runtime_profiles` does not re-check it, and a leaked engine and its listeners can collide with the next probe run. The same `finally` swallows any `OSError` from unlinking the per-run engine log, so logs that can hold endpoint details accumulate on a root-run sentinel with no signal. Both failures become visible in the report.

## Acceptance criteria

1. `stop_process` returns whether the process is confirmed exited (or raises), and every caller, including the `finally` blocks, maps an unconfirmed exit to a categorical cleanup error verdict.
2. The engine log is removed with `unlink(missing_ok=True)`; any other `OSError` adds a categorical cleanup flag to the report or one stderr warning without the log content.
3. Regression tests use a stub process whose `kill`/`wait` time out and a log path whose unlink fails, and assert the cleanup verdict and flag; both fail on the current code.
4. The existing liveness tests (`tests/unit/test_protocol_liveness.py` and siblings) pass.

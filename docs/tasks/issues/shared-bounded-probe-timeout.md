---
id: SCR-1796397612313555
title: Bound the spare and canary probes when no timeout tool exists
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
related_tasks: [SCR-1796397953358001, MON-1796397838235578]
---

## Goal

`run_timeout` in `scripts/warm-spare-watcher.sh` runs its command with no limit when neither `timeout` nor `gtimeout` exists (stock macOS). The `/dev/tcp` reachability probe can then hang on a silently dropped SYN, the cron run never ends, and overlapping runs pile up. The same wrapper is copied into `scripts/tspu-canary.sh`, `scripts/test-tls-policing.sh` and `scripts/idle-cycle-measure.sh`, and `docs/decisions/0025-operator-script-decisions.md` records the unbounded fallback as intended. One shared helper bounds the command on every platform or refuses.

## Acceptance criteria

1. One sourced helper under `scripts/` provides `run_timeout`; the four scripts use it and no copy remains.
2. Without `timeout` and `gtimeout` the helper still enforces the limit (a background kill after the deadline) or fails closed with a clear message; it never runs the command unbounded.
3. A regression test runs the helper with a `PATH` that has neither tool and a command that sleeps past the limit, and asserts that it returns within the limit with the timeout status; it fails on the current code.
4. The ADR entry "Client-side probe scripts use a portable timeout wrapper" describes the new fallback.

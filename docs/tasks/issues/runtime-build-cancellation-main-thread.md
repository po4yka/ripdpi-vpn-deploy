---
id: ANS-1796397452090510
title: Install build cancellation handlers only on the main thread
kind: bug
status: backlog
area: ansible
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

`_build_cancellation` in `ansible/roles/runtime-release/files/runtime_build_receipt.py` catches `ValueError` from `signal.signal` and silently drops SIGINT/SIGTERM cancellation, only so that `tests/unit/test_runtime_build_receipt.py` can run converge from a `threading.Thread`. Any other `ValueError` is swallowed too, and a production caller off the main thread silently loses build cancellation. The helper checks the thread explicitly and lets other errors propagate.

## Acceptance criteria

1. `_build_cancellation` installs the handlers when it runs on the main thread and does not catch `ValueError` from `signal.signal`.
2. Off the main thread it either refuses with a categorical error or the threaded tests drive the CLI in a subprocess; no silent loss of cancellation remains.
3. A regression test sends SIGTERM to a build run on the main thread and observes cancellation, and a test shows that a `ValueError` raised by `signal.signal` on the main thread propagates.
4. `python3 -m pytest tests/unit/test_runtime_build_receipt.py` passes.

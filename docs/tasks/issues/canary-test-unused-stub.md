---
id: TST-1796397673583954
title: Remove the unused lookup stub from the canary tests
kind: chore
status: backlog
area: testing
priority: low
risk: standard
owner: unassigned
parent: null
blocked_by: []
spec_mode: not-required
openspec_change: null
created: 2026-12-04
updated: 2026-12-04
spec_reason: test-only
related_tasks: [SCR-1796397953358001, MON-1796397838235578]
---

## Goal

`_run_canary` in `tests/unit/test_tspu_canary.py` installs a `whois` stub that `scripts/tspu-canary.sh` never calls. The dead setup misleads readers about the script's dependencies. The stub goes.

## Acceptance criteria

1. The `_make_stub(stub_bin, "whois", ...)` call is removed from `tests/unit/test_tspu_canary.py`.
2. `git grep whois -- scripts/tspu-canary.sh tests/unit/test_tspu_canary.py` finds nothing.
3. `python3 -m pytest tests/unit/test_tspu_canary.py` passes unchanged; the remaining stubs still cover every external command the script calls.

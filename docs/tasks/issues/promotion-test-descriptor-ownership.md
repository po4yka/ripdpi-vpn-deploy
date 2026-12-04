---
id: TST-1796397641429731
title: Close only test-owned descriptors in the promotion tests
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
related_tasks: []
---

## Goal

Four cleanup blocks in `tests/unit/test_tailnet_network_promotion.py` (the Executor pipe test, the controller input close test and two `SavedPlan` invalid-descriptor tests) call `os.close` on a descriptor in `finally` and swallow `OSError`, because the code under test may already have closed it. If the number was reused by another open after that first close, the test closes an unrelated descriptor, and the tests never show whether the code under test actually closed it. The tests track ownership and assert the close.

## Acceptance criteria

1. No `except OSError: pass` around `os.close` remains in the file.
2. Where the code under test takes ownership, the test hands it a `dup` or records the transfer, and asserts with `os.fstat` (expecting `EBADF`) that the code closed it on the rejection path.
3. The test closes only descriptors it still owns, through one shared helper used by all four tests.
4. The four tests pass, and the `SavedPlan` tests fail if `SavedPlan` stops closing an invalid descriptor.

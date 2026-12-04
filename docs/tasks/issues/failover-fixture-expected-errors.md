---
id: TST-1796397657998406
title: Surface unexpected errors in the failover test fixtures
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

The relay and SOCKS fixtures in `tests/unit/test_transport_destination_failover.py` swallow every `OSError` (and, in the SOCKS handler, every `ValueError`) because cancellation and reset tests close sockets under them. Unexpected fixture faults — bind or permission errors, protocol bugs, request parsing errors — are hidden as well, so a failover test can pass or hang for the wrong reason. The fixtures tolerate only the expected disconnect errors and surface anything else.

## Acceptance criteria

1. The relay handler catches only `ConnectionResetError`, `BrokenPipeError`, `ConnectionAbortedError` and `EBADF` after its own socket was closed.
2. The SOCKS handler catches only those disconnect errors and the specific malformed-request error the tests send on purpose.
3. Any other exception in a fixture thread is stored, and fixture teardown asserts that none occurred.
4. A regression case injects an unexpected error into a fixture handler and shows that the test fails; the existing failover tests pass.

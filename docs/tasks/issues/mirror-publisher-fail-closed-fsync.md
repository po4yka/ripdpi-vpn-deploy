---
id: ANS-1796397463543333
title: Drop the non-Linux fsync tolerance from the mirror publisher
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

`_fsync_path` and `_remove_stage_tree` in `ansible/roles/subscription-host/templates/vpn-sub-mirror.py.j2` swallow `EINVAL` from a directory fsync whenever `sys.platform` is not `linux`, only so that local macOS test fixtures pass. The durability path carries a test-environment branch, and tests on a developer machine do not exercise the real fail-closed fsync behaviour. Every fsync failure raises, and the tests handle the platform at the `os.fsync` boundary instead.

## Acceptance criteria

1. Both `sys.platform`/`EINVAL` branches are removed; any fsync error raises.
2. `tests/unit/test_subscription_mirror.py` monkeypatches `os.fsync` where a test needs directory fsync on a non-Linux host, or skips only those directory-fsync assertions there.
3. A regression test makes the directory fsync raise `EINVAL` and asserts that publication fails.
4. `make snapshot-check` passes after the golden refresh.

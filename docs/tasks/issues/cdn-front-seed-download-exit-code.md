---
id: ANS-1796397439427323
title: Tolerate only a download failure when seeding the CDN prefix list
kind: bug
status: backlog
area: ansible
priority: medium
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

The task "Seed CF prefix list (first run)" in `ansible/roles/cdn-front/tasks/enable.yml` treats any non-zero exit as a transient network failure when stderr contains `curl`, `wget` or one of three resolver or connection phrases. The refresh script's own diagnostics, nginx or nft errors that mention a path or URL with `curl`, or any quoted curl output therefore pass, and a genuine misconfiguration converges green with no prefix cache. `refresh-cf-prefixes` reports a download failure with one reserved exit code, and the task tolerates only that code.

## Acceptance criteria

1. `ansible/roles/cdn-front/templates/refresh-cf-prefixes.sh.j2` exits with one documented reserved code when the prefix download fails and with other codes for every other failure.
2. The seed task's `failed_when` accepts exit 0 and the reserved code only; no stderr substring matching remains.
3. `tests/unit/test_cdn_prefix_refresh.py` gains cases for a download failure (tolerated) and a non-network failure whose stderr mentions `curl` (fails the task); the second case fails on the current code, which tolerates that stderr, and passes after the fix.
4. The reserved exit code is documented in the role defaults or in a decision record under `docs/decisions/`.

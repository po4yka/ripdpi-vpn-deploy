---
id: SCR-1797058689734391
title: Fix protocol policy and capacity failures from the P2 audit
kind: bug
status: review
area: scripts
priority: medium
risk: high
owner: Deployment maintainers
parent: null
blocked_by: []
spec_mode: required
openspec_change: scr-1797058689734391-fix-p2-audit-failures
created: 2026-12-12
updated: 2026-12-12
related_tasks: []
status_detail: Targeted transport, client export, routing, journal and smoke tests passed. Full local and hosted checks follow.
---

## Goal

Keep transport policy consistent across runtime, export, rotation and routing. Keep device operations and UDP sessions available under repeated use.

## Acceptance criteria

Cover findings 14 through 20 with behavioral checks. Verify Hysteria profiles, policy-bound IPv6 refusal, node-wide AWG allocation, empty REALITY cohorts, literal direct rules, bounded device history and UDP reuse under churn.

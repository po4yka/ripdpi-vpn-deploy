---
id: SCR-1797049457431581
title: Fix subscription, network and verification failures from the P1 audit
kind: bug
status: review
area: scripts
priority: high
risk: high
owner: Deployment maintainers
parent: null
blocked_by: []
spec_mode: required
openspec_change: scr-1797049457431581-fix-p1-audit-failures
created: 2026-12-12
updated: 2026-12-12
related_tasks: []
status_detail: P1 fixes and regression tests implemented. Pull request validation and deployment evidence remain separate.
---

## Goal

Make subscription delivery recoverable and verify the data path, observations and backup destination before reporting success.

## Acceptance criteria

Exercise all thirteen P1 regressions. Require valid, device-bound grants, recoverable publication, correct listener and XHTTP checks, reliable health and source evidence, and safe replica admission. Record the local gate and PR checks separately from any real deployment.

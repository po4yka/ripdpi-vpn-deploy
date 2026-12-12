---
id: OPS-1797062557215404
title: Unify reviewed fleet and device operations
kind: feature
status: review
area: operations
priority: critical
risk: high
owner: Operations
parent: null
blocked_by: []
spec_mode: required
openspec_change: ops-1797062557215404-reviewed-control-plane
created: 2026-12-12
updated: 2026-12-12
related_tasks: []
---

## Goal

Use one reviewed operation for each deployment, device change and recipient handoff.

## Acceptance criteria

Bind each mutation to reviewed inputs. Verify completed operations without reopening them.
Exercise credential retirement, rotation, replacement, interrupted publication and recovery
with offline fixtures. Run the repository checks and report hosted checks separately.
Do not close the feature on refusal paths or unverified deployment claims.

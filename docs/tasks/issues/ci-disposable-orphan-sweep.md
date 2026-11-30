---
id: CIC-1796032420749051
title: Remove disposable CI servers that outlived their run
kind: feature
status: doing
area: ci
priority: high
risk: high
owner: CI maintainer
parent: null
blocked_by: []
spec_mode: required
openspec_change: cic-1796032420749051-ci-disposable-orphan-sweep
created: 2026-11-30
updated: 2026-11-30
related_tasks: []
---

## Goal

A disposable CI server whose own run could not destroy it (lost runner, stopped
cleanup step) is removed by a scheduled, fail-closed sweep instead of staying
paid until a person notices it.

## Acceptance criteria

- A daily and manually dispatched workflow in the `ci-real-deploy` environment
  selects only servers with the exact disposable CI identity that are older
  than four hours, and removes them with their attached disks.
- Any listing, shape or creation-time error, or a partial CI identity, deletes
  nothing and fails the job; non-CI servers are never selected.
- The job reports removed and failed CI environment names and fails when a
  leftover cannot be removed.
- Fake-API tests cover fresh, old, non-CI and listing-failure cases.

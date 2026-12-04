---
id: ANS-1796397696058626
title: Remove the ignored subscription bootstrap directory setting
kind: chore
status: backlog
area: ansible
priority: low
risk: standard
owner: unassigned
parent: null
blocked_by: []
spec_mode: required
openspec_change: ans-1796397696058626-refuse-subscription-bootstrap-dir
created: 2026-12-04
updated: 2026-12-04
related_tasks: []
---

## Goal

`ansible/roles/subscription-host/defaults/main.yml` keeps `subscription.bootstrap_dir: ""` only for backward compatibility; no task, template, script or `vpnd` code reads it. An inventory that still sets it believes it chooses the bootstrap payload path while the value is ignored. The key leaves the role defaults, and the role refuses a non-empty `subscription.bootstrap_dir` with a message that points at `subscription.subscription_dir`.

## Acceptance criteria

1. `subscription.bootstrap_dir` no longer appears in `ansible/roles/subscription-host/defaults/main.yml`, and `git grep bootstrap_dir -- ansible scripts vpnd secrets tests` finds only the refusal, its test and the role note from criterion 4.
2. `ansible/roles/subscription-host/tasks/enable.yml` refuses a non-empty `subscription.bootstrap_dir` before any host change, in normal and check mode, and the message names `subscription.subscription_dir`.
3. A regression test evaluates the role entry with `subscription.bootstrap_dir` set and asserts the refusal; a run without the key converges as before (`make molecule-test ROLE=subscription-host` idempotence unchanged).
4. `ansible/roles/subscription-host/CLAUDE.md` or the subscription how-to records the removal for operators who still carry the key.

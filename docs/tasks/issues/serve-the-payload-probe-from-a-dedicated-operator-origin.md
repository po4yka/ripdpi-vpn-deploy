---
id: ANS-1795975692822275
title: Serve the payload probe from a dedicated operator origin
kind: feature
status: backlog
area: ansible
priority: high
risk: high
owner: Operator
parent: null
blocked_by: []
spec_mode: required
openspec_change: payload-origin-host
created: 2026-11-29
updated: 2026-11-29
related_tasks: []
---

## Goal

A dedicated operator-owned host serves `https://<name>/__throttle_probe` with the canonical payload bytes, so the protocol-liveness promotion proof that main requires for every ordinary deploy of the production nodes can pass again.

## Acceptance criteria

- The `payload_origin` Molecule scenario passes converge, idempotence and verify in CI.
- The playbook refuses a VPN host, a wrong Tailnet tag and more than one host before any change.
- The live origin returns verdict `ok` from `make probe-payload-throttle HOST=<name> UPLOAD=1`, and a cloud sentinel node receives `200 131072` from the probe URL.
- The probe URL is recorded in the private operator kit, not in Git.

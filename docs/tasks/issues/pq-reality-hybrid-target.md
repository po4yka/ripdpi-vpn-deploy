---
id: XRY-1796296442092933
title: Admit only REALITY targets that select X25519MLKEM768
kind: feature
status: backlog
area: xray-config
priority: medium
risk: high
owner: unassigned
parent: null
blocked_by: []
spec_mode: required
openspec_change: xry-1796296442092933-pq-reality-hybrid-target
created: 2026-12-03
updated: 2026-12-03
related_tasks: [SEC-1796287450681858, ANS-1796295992948470]
---

## Goal

P0 sessions use hybrid key agreement for every client that offers it, because target validation admits only borrowed REALITY targets that select X25519MLKEM768. An authenticated REALITY session mirrors its target's group, so this needs no client field and leaves the ADR 0006 HOLD on VLESS Encryption unchanged. This is the fourth gap in the ranking of `docs/research/pq-key-agreement-inventory-2026-12.md`.

## Acceptance criteria

- Target validation reports `hybrid`, `classical` or `unavailable` for each validated name, with no target name in the report.
- Admission refuses a borrowed candidate that is not `hybrid` and leaves the accepted target unchanged.
- The monitor reports an accepted target that is `classical` on two consecutive runs and changes nothing else.
- Owned self-steal targets report their group without refusal.
- The current accepted target is validated, and a hybrid candidate replaces it if it is classical.

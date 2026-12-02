---
id: SEC-1796189857666793
title: Measure whether an owned REALITY target extends node address lifetime
kind: research
status: backlog
area: security
priority: medium
risk: standard
owner: primary
parent: null
blocked_by: [SEC-1796189487243148]
spec_mode: not-required
openspec_change: null
created: 2026-12-02
updated: 2026-12-02
spec_reason: research-only
related_tasks: []
---

## Goal

A measured answer to whether P0 nodes should use the owned self-steal REALITY target by default. A public guide from September 2026 names a certificate of large unrelated sites on a small hosting address as a scanner signal, which is what a borrowed REALITY target presents. Public reports from the same period also describe blocks of self-steal nodes. Neither claim is measured, so the default must come from the operator's own comparison.

## Acceptance criteria

- A method fixes node pairs per hoster family, an equal client load, and the evidence: filtered-side address attestations and exposure audit findings over at least four weeks.
- A report under `docs/measurements/` gives address lifetime and reachability per arm, the sample size and the limits; fewer than two pairs per arm is recorded as inconclusive.
- The `reality-self-steal` row of decision 0002 records the outcome, and a follow-up task promotes the owned target or records why the default stays borrowed.
- The renewal prerequisite (`SCR-1793858662430806`) is named in the follow-up if promotion is chosen.

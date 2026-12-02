---
id: OPS-1796188499111983
title: Rotate a blocked split-hop egress address without client reissue
kind: feature
status: backlog
area: operations
priority: high
risk: high
owner: primary
parent: null
blocked_by: [ANS-1794231660855533, SCR-1794283047368821, MON-1795705539639667]
spec_mode: required
openspec_change: ops-1796188499111983-split-hop-egress-rotation
created: 2026-12-02
updated: 2026-12-02
related_tasks: []
---

## Goal

When domestic networks block the address that a split-hop Node B uses for recipient traffic, the operator detects it and moves Node B to a new egress address. Node A, its client-facing address and every issued client bundle stay unchanged.

## Acceptance criteria

- The node-initiated direction probe runs on Node B, and a failure toward domestic targets is reported as an egress block of that pair, separate from client-direction failures on Node A.
- A documented operator path replaces the Node B egress IPv4, either by a new address generation as in `rotate-service-ip` or by recreating Node B, with no change on Node A and no bundle re-emit.
- The tunnel reconnects after the change because Node A authenticates Node B by key only; recipient traffic stays stopped, not rerouted through Node A, until the tunnel is back.
- Staging evidence: on one pair, a rotation keeps an authenticated client working with its unchanged bundle, and a recipient echo shows the new egress address.
- No address is written to the repository or to a tracked file.

---
id: OPS-1796187101182362
title: Promote split-hop from pilot to the production family path
kind: feature
status: backlog
area: operations
priority: high
risk: high
owner: primary
parent: null
blocked_by: [ANS-1794231660855533, SCR-1794283047368821, ANS-1795260057878312, ANS-1794322927427537, ANS-1794574965811688, ANS-1794336591509212, ANS-1794373808075617, ANS-1795163654691828, OPS-1796188499111983]
spec_mode: required
openspec_change: ops-1796187101182362-split-hop-production-promotion
created: 2026-12-02
updated: 2026-12-02
related_tasks: []
---

## Goal

A production family cohort can run as a split-hop pair: Node A only accepts client flows and Node B is the only address that recipient sites see. When domestic platforms block the address that sources recipient traffic, the client-facing address and every issued client bundle stay valid. Decision 0003 moves from pilot to an accepted production option, with recorded evidence.

## Acceptance criteria

- A staging pair passes live acceptance with family egress, fail-closed teardown and a transportless Node B: authenticated client traffic for every enabled family transport leaves from Node B, and stopping the tunnel stops that traffic instead of falling back to Node A.
- A soak of at least 72 hours on the staging pair records that Node A sources no recipient flow, or the operator records an explicit waiver for the flow-data step of the pilot procedure.
- Decision 0003, the tiering table in decision 0002, the pilot guide and the deploy runbook describe split-hop as a production option for family cohorts, with its cost, its failure mode and the hoster-diverse placement rule of decision 0007.
- The production family profile enables the pair with documented toggles; the deploy path refuses a Node A with family egress and no paired Node B.
- The procedure that replaces a blocked Node B egress address (`OPS-1796188499111983`) is a prerequisite and is linked from the runbook.
- Production enablement of each pair stays an operator-authorized live action.

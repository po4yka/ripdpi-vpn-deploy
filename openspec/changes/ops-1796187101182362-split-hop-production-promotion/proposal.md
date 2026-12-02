# Change: Promote split-hop from pilot to the production family path

Task ID: `OPS-1796187101182362`

## Why

Public reports from August to November 2026 describe mass blocks of foreign VPS addresses from domestic networks, including whole /24 blocks. The strongest single datapoint: an operator ran one VPS with one address for client ingress and a second address for egress, and only the egress address was blocked, within about two days. A repeat with every inbound port and ICMP closed on the new egress address was blocked again after about 25 hours. A published ministry requirement asks large domestic platforms to detect VPN users and report new VPN server addresses. Together these point to blocks of the address that sources recipient traffic toward domestic platforms, not to probing of the listener. Treat the reports as unverified public datapoints.

Decision 0003 already separates these roles: Node A accepts clients and Node B sources every recipient flow. The family egress task (`ANS-1794231660855533`) names the application-reported egress match as a second reason for the topology. Split-hop stays a RESEARCH pilot, so no production cohort gets this protection today.

## What Changes

- Run the staging live acceptance of the in-flight split-hop tasks as one promotion gate, plus a soak that shows Node A sources no recipient flow.
- Move decision 0003 from pilot to an accepted production option, and move the split-hop roles from RESEARCH to TACTICAL in the decision 0002 tiering table.
- Give the production family profile documented toggles for a pair, and refuse a family-egress Node A without its paired Node B.
- Update the pilot guide, the deploy runbook and the placement rule so that A and B follow decision 0007 hoster diversity.
- Overlap: the role, firewall and Terraform behaviour belongs to the blocking tasks and does not change here. Rotation of a blocked Node B egress address belongs to `OPS-1796188499111983`.

## Capabilities

### New Capabilities

- `operations/split-hop-production-path`: promotion gate, production toggles and the pair refusal for split-hop family cohorts.

### Modified Capabilities

- None.

## Impact

- Ansible: production family profile files in `ansible/group_vars/` and the `site.yml` pair refusal.
- Docs: decisions 0002, 0003 and 0007, `docs/how-to/split-hop-pilot.md`, `docs/how-to/deploy.md`, `docs/how-to/multi-cohort.md`.
- Cost: each protected cohort needs two VPS.

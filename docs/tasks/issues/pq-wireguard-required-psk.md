---
id: ANS-1796296225974174
title: Require a preshared key on cascade and split-hop WireGuard tunnels
kind: feature
status: backlog
area: ansible
priority: medium
risk: high
owner: unassigned
parent: null
blocked_by: []
spec_mode: required
openspec_change: ans-1796296225974174-pq-wireguard-required-psk
created: 2026-12-03
updated: 2026-12-03
related_tasks: [SEC-1796287450681858]
---

## Goal

Every cascade and split-hop WireGuard tunnel mixes a required preshared key into its handshake, so that recorded inter-node traffic stays confidential after a break of X25519. This is the third gap in the ranking of `docs/research/pq-key-agreement-inventory-2026-12.md`.

## Acceptance criteria

- Secrets validation refuses a missing, empty or malformed `preshared_key` in `cascade_secrets`, `split_hop_ingress_secrets` and `split_hop_egress_secrets`.
- The four tunnel templates always render `PresharedKey`, and no role default is empty.
- A check refuses different split-hop ingress and egress keys.
- A staging tunnel pair passes a handshake and data path with the key before the live pairs change.

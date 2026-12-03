---
id: ANS-1796295992948470
title: Offer X25519MLKEM768 first in the nginx TLS profiles on OpenSSL 3.5
kind: feature
status: backlog
area: ansible
priority: high
risk: high
owner: unassigned
parent: null
blocked_by: []
spec_mode: required
openspec_change: ans-1796295992948470-pq-nginx-hybrid-group
created: 2026-12-03
updated: 2026-12-03
related_tasks: [SEC-1796287450681858]
---

## Goal

P1 XHTTP, the REALITY self-steal site and the subscription host select the hybrid X25519MLKEM768 group for every client that offers it, on every node whose OpenSSL accepts it. This is the second gap in the ranking of `docs/research/pq-key-agreement-inventory-2026-12.md`: the subscription host delivers per-device credentials over classical TLS today, and the self-steal site decides the P0 group of its node.

## Acceptance criteria

- On OpenSSL 3.5 and later, the three profiles render `X25519MLKEM768:X25519:prime256v1:secp384r1`; a hybrid client gets X25519MLKEM768 and a classical client gets X25519.
- On older OpenSSL, the three profiles render the classical list and `nginx -t` passes.
- Managed public TLS is qualified on Debian 13 with an exact Certbot pin, and the certificate key type is set to ECDSA P-256 explicitly.
- A Debian 13 staging node shows the selected group for both client kinds.

---
id: SEC-1796296656683615
title: Measure client key shares and node TLS library versions for the post-quantum inventory
kind: research
status: backlog
area: security
priority: medium
risk: standard
owner: unassigned
parent: null
blocked_by: []
spec_mode: not-required
openspec_change: null
created: 2026-12-03
updated: 2026-12-03
spec_reason: research-only
related_tasks: [SEC-1796287450681858, ANS-1796295992948470, XRY-1796296442092933]
---

## Context

The post-quantum inventory of SEC-1796287450681858 left five items unchecked. The P2 group depends on the client key share, and only the official Hysteria client was measured. The nginx migration ANS-1796295992948470 depends on which nodes run OpenSSL 3.5. The REALITY target migration XRY-1796296442092933 assumes that the supported clients offer X25519MLKEM768.

## Goal

The inventory page states, from observation, the key shares of the supported clients for P0 and P2, the nginx and OpenSSL versions on each current node, the Go version of the Naive build, the WARP tunnel key agreement and the Hysteria ECH key type.

## Acceptance criteria

- The P0 and P2 key shares of the pinned sing-box client and of the RIPDPI client are captured and recorded.
- The nginx and OpenSSL package versions of every current node are recorded, read through the managed read-only path.
- The Go version of the Naive build, the WARP tunnel key agreement and the Hysteria ECH key type are recorded, each with its source.
- Each new gap has its own portfolio task, or a reason in the record why it needs none.
- The record holds no address, key, share link or other secret value.

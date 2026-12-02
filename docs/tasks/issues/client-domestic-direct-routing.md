---
id: SCR-1796189050566292
title: Route domestic destinations outside the tunnel in emitted client profiles
kind: feature
status: backlog
area: scripts
priority: high
risk: high
owner: primary
parent: null
blocked_by: []
spec_mode: required
openspec_change: scr-1796189050566292-client-domestic-direct-routing
created: 2026-12-02
updated: 2026-12-02
related_tasks: []
---

## Goal

Profiles that the repository emits for clients send traffic to domestic destinations directly, not through the node. Domestic platforms then see the device's own address in ordinary requests, and the node's egress address stops appearing in their logs. Fewer node addresses burn, and the profile no longer depends on each user configuring split tunneling by hand.

## Acceptance criteria

- The sing-box payload in `scripts/client_payload.py` routes destinations that match an operator-pinned domestic dataset to `direct`, and resolves their names through a direct resolver, before the `select` fallback.
- The dataset is pinned by version and digest and is supplied by the operator; the repository names no country, carrier or network.
- The rule is on by default for new profiles, and a per-device option turns it off; the existing per-app flags keep their precedence.
- The bundle contract and its reference page state the new payload rules; the paired RIPDPI consumer change is filed in the client repository and linked by qualified ID before release.
- Unit tests render a payload with and without the option and assert the rule order; `scripts/validate-bundle.py` accepts the new payload.
- The reference page states the limit: routing does not hide the VPN from an application that inspects interfaces or binds a socket to the tunnel.

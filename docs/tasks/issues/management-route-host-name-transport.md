---
id: SCR-1796397760296147
title: Measure the management route for a host-name transport
kind: bug
status: backlog
area: scripts
priority: low
risk: standard
owner: unassigned
parent: null
blocked_by:
  - SCR-1795082568279731
spec_mode: required
openspec_change: scr-1796397760296147-management-route-host-name-transport
created: 2026-12-04
updated: 2026-12-04
related_tasks: []
---

## Goal

`require_management_route` in `scripts/deploy-controller.py` measures the Tailnet route before a dry-run or deploy changes a node, but returns without a probe when the inventory transport is a host name: `ipaddress.ip_address` raises `ValueError` and the gate silently passes. REQ-OPS-ROUTE-SCOPE in `openspec/specs/operations/management-route-warmup/spec.md` currently requires exactly that (host-name transports get no probe), so this change modifies the requirement rather than restoring it. A slow or lossy Tailnet route reached through a MagicDNS or other host name is never measured. The controller resolves a host-name transport and applies the same warm-up and ten-probe gate when it resolves into the Tailnet ranges.

## Acceptance criteria

1. A host-name transport that resolves into `100.64.0.0/10` or `fd7a:115c:a1e0::/48` gets the warm-up probe and the ten-probe measurement, with the existing thresholds and refusal categories.
2. A host-name transport that resolves only to public addresses gets no probe, as a public address does today.
3. A host-name transport that cannot be resolved refuses with `management-route-unmeasured` before the readiness probe; the report names no address or host name.
4. Unit tests in `tests/unit/test_deploy_controller.py` cover the three cases with a stubbed resolver and the stub `tailscale` binary; the Tailnet case fails on the current code.
5. The `operations/management-route-warmup` spec and `docs/how-to/deploy.md` describe host-name transports.

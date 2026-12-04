## Context

`require_management_route` parses the transport with `ipaddress.ip_address` and returns on `ValueError`. The rendered inventory can carry a host name as the transport.

## Goals / Non-Goals

- Goal: every transport that reaches a node over the operator Tailnet is measured before the node changes.
- Non-goal: changing the probe count, thresholds, refusal categories or the CI handoff exemption.

## Decisions

- Resolve with `socket.getaddrinfo` under the controller's existing command deadline, and treat the name as a Tailnet transport when any resolved address is inside the Tailnet ranges. Rejected: `tailscale ip <name>` only, because it answers only for peers and would miss a non-MagicDNS name that points into the Tailnet.
- Probe the original name with `tailscale ping`, so the measurement follows the same resolution as SSH.
- An unresolvable name refuses with `management-route-unmeasured`. SSH could not reach it either, and a silent pass is the defect being fixed.
- Reports keep naming only the route kind and the median.

## Contracts and ownership

- `scripts/deploy-controller.py`, `tests/unit/test_deploy_controller.py`, `docs/how-to/deploy.md`. One writer, after `SCR-1795082568279731` lands.

## Risks / Trade-offs

- A split-horizon name may resolve differently for the controller and for SSH -> both run on the same controller with the same resolver.
- Resolution adds latency -> one lookup per host per run, bounded by the existing deadline.

## Migration Plan

Forward only. Literal-address transports keep their behaviour. Rollback reverts the change.

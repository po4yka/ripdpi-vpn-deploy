# Change: Measure the management route for a host-name transport

Task ID: `SCR-1796397760296147`

## Why

The deploy controller measures the operator Tailnet route before a dry-run or deploy changes a node. It recognises a Tailnet transport only when the inventory transport is a literal address. When the transport is a host name, such as a MagicDNS name, address parsing fails and the gate returns without a probe, so a lossy or slow route reaches the playbook unmeasured.

## What Changes

- Resolve a host-name transport before the route gate. A name that resolves into the Tailnet ranges gets the same warm-up probe and ten-probe measurement as a Tailnet address.
- A name that resolves only to public addresses keeps the current behaviour: no probe.
- A name that cannot be resolved refuses with `management-route-unmeasured`.

## Capabilities

### New Capabilities

- None.

### Modified Capabilities

- `operations/management-route-warmup`: REQ-OPS-ROUTE-SCOPE covers host names that resolve into the Tailnet ranges.

## Impact

- Scripts: `scripts/deploy-controller.py` (`require_management_route`).
- Tests: `tests/unit/test_deploy_controller.py`.
- Docs: `docs/how-to/deploy.md`.
- Order: after `SCR-1795082568279731`, which owns the same function and is still open.

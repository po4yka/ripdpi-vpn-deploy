# SCR-1796397760296147: Measure the management route for a host-name transport

## Objective

A dry-run or deploy whose inventory transport is a host name in the operator Tailnet measures the management route before the node changes, instead of skipping the gate.

## Ownership

`scripts/deploy-controller.py`, `tests/unit/test_deploy_controller.py`, `docs/how-to/deploy.md`. One writer, after `SCR-1795082568279731`.

## Verification

Planning: `./taskctl validate` and strict OpenSpec validation. Implementation: `python3 -m pytest tests/unit/test_deploy_controller.py` and `make docs-check`. Dry-run: an authorized dry-run over a host-name Tailnet transport prints the route kind and median before the first playbook.

## Execution

- [ ] SCR-1796397807042403 Resolve host-name transports in require_management_route, gate Tailnet results, refuse unresolvable names, with stub resolver and tailscale tests and the deploy how-to update #bug !low @item:SCR-1796397760296147

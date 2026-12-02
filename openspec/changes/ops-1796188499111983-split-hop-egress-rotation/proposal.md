# Change: Rotate a blocked split-hop egress address without client reissue

Task ID: `OPS-1796188499111983`

## Why

Public reports from November 2026 describe blocks of the egress address of a two-address VPS within one to two days, while the ingress address stayed reachable. On a split-hop pair, Node B carries every recipient flow, so it is the address that is expected to burn first. A blocked egress address also breaks recipient traffic toward domestic sites, which reports describe as a failure of even a plain HTTPS request from the blocked host. Treat the reports as unverified public datapoints.

Today the rotation tooling (`docs/how-to/rotate-service-ip.md`, `fleet-health-rotation`) targets the client-facing address. Rotating it on a pair would reissue clients for no reason, and the block detection hint has no way to name Node B.

## What Changes

- Run the node-initiated direction probe (`MON-1795705539639667`) on Node B and label its result as the egress of the pair.
- Document and implement the Node B egress replacement: a new address generation or a recreation of Node B, with no Node A change and no bundle re-emit.
- Keep the fail-closed property during the change: no recipient traffic leaves from Node A.
- Overlap: `fleet-health-rotation` keeps its semantics for client-facing addresses. The probe itself belongs to `MON-1795705539639667`; this change adds the Node B placement and the pair label only.

## Capabilities

### New Capabilities

- `operations/split-hop-egress-rotation`: detection and replacement of a blocked Node B egress address.

### Modified Capabilities

- None.

## Impact

- Ansible: probe placement on the split-hop egress profile.
- Terraform: the address generation path for a Node B, if the provider root supports it.
- Docs: `docs/how-to/rotate-service-ip.md` or a new split-hop section in `docs/how-to/rotate.md`, and `docs/how-to/split-hop-pilot.md`.

# OPS-1796188499111983: Rotate a blocked split-hop egress address without client reissue

## Objective

When domestic networks block the address that a split-hop Node B uses for recipient traffic, the operator detects it and moves Node B to a new egress address. Node A, its client-facing address and every issued client bundle stay unchanged.

## Ownership

Probe placement on the split-hop egress profile, block hint annotations (serialized after `MON-1795705539639667`), the Node B address path in the provider root, `docs/how-to/rotate.md` or `docs/how-to/rotate-service-ip.md`, and `docs/how-to/split-hop-pilot.md`. One writer.

## Execution

- [ ] OPS-1796188611529655 Place the node-initiated direction probe on Node B and label its result as the pair egress in the block hint, with promtool cases #feature !high @item:OPS-1796188499111983
- [ ] OPS-1796188721583153 Implement and document the Node B egress replacement without a Node A change or bundle re-emit #feature !high @item:OPS-1796188499111983
- [ ] OPS-1796188793946433 Collect staging evidence: rotate Node B on one pair with an unchanged client bundle and a recipient echo of the new address #feature !high @item:OPS-1796188499111983

## Verification

Planning: `./taskctl validate`, strict OpenSpec validation and `make docs-check`. Implementation: promtool cases for the pair egress hint, the provider root tests if it changes, `make docs-check`, then `make check`. Staging: one Node B replacement on a pair with an authenticated client and an unchanged bundle.

# SCR-1796189050566292: Route domestic destinations outside the tunnel in emitted client profiles

## Objective

Profiles that the repository emits for clients send traffic to domestic destinations directly, not through the node, so the node's egress address stops appearing in domestic platforms' logs.

## Ownership

`scripts/client_payload.py`, `scripts/emit-bundle.sh` options, their unit tests, `docs/reference/ripdpi-bundle.md`, and the schema only if the payload shape changes. One writer. The RIPDPI consumer change belongs to the client repository.

## Execution

- [ ] SCR-1796189183771265 Add the pinned domestic dataset input, the direct route and DNS rules and the per-device opt-out to the sing-box payload, with unit tests #feature !high @item:SCR-1796189050566292
- [ ] SCR-1796189262302269 Document the payload rules and limits in the bundle reference and file the paired RIPDPI consumer change #feature !high @item:SCR-1796189050566292
- [ ] SCR-1796189343408378 Collect staging client evidence: a refreshed device reaches a domestic echo from its own address and a foreign echo through the node #feature !high @item:SCR-1796189050566292

## Verification

Planning: `./taskctl validate`, strict OpenSpec validation and `make docs-check`. Implementation: the client payload unit tests, `scripts/validate-bundle.py` on a rendered bundle, `make task-federation PEER_ROOT=<RIPDPI checkout>`, then `make check`. Client: one refreshed staging device with the rule on and one with the opt-out.

## Context

Node B initiates the WireGuard tunnel to Node A. Node A's peer entry holds Node B's public key and no endpoint, so Node A accepts Node B from any source address. Node B publishes no client listener. A new egress address on Node B therefore changes nothing that a client or Node A holds.

## Goals / Non-Goals

- Goal: detect a blocked Node B egress address and replace it with no client reissue and no Node A deploy.
- Non-goal: automatic rotation. The block detection output stays advice; the operator authorizes each replacement.
- Non-goal: any address, hostname, key or provider account in the repository.

## Decisions

- Detection reuses the node-initiated probe, placed on Node B. A failure toward domestic targets on Node B, with client-direction success on Node A, is an egress block. Rejected: a probe from Node A through the tunnel, because it mixes tunnel faults with the block.
- Replacement prefers recreation of Node B when the provider root has no address generation for it, because Node B is transportless and recreation is cheap. Rejected: moving the egress to Node A for the duration, because it breaks the fail-closed property.
- The new address passes no filtered-side admission check, because no client connects to it. Its domestic reachability is checked by the same Node B probe after the change.

## Contracts and ownership

- Probe placement and pair label: one writer, after `MON-1795705539639667` lands.
- Runbook and Terraform path: same writer, same change.

## Risks / Trade-offs

- The new address can sit in an already blocked /24 -> run the Node B probe before closing the replacement, and recreate again on failure.
- A recreated Node B needs the transportless promotion proof (`SCR-1794283047368821`) -> the runbook uses that path.

## Migration Plan

Forward only. Rollback is another replacement; the old address is not reused.

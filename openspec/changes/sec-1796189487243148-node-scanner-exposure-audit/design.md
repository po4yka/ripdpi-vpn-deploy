## Context

The listener contract lists every public port per node. REALITY nodes answer a probe with the borrowed target's certificate unless the owned self-steal target is enabled. Decoy sites answer bare-address requests.

## Goals / Non-Goals

- Goal: see each node as a scanner does and fail on exposure that no node needs.
- Non-goal: changing node behaviour; fixes go to the owning role tasks.
- Non-goal: asking any third-party index or scanning service about a node address.

## Decisions

- Scan from the operator host only, one exact node per run, with a bounded port set: the full TCP range at a low rate plus the UDP ports in the contract. Rejected: a public scan index, because it discloses the address.
- Compare against the listener contract instead of a fixed port list. Rejected: a hard-coded list of panel ports, because the contract already says what is allowed; ports named in public reports are only examples in the reference.
- Certificate names are classified against the operator's owned names from the secrets gate: owned, borrowed REALITY target, or foreign. Only foreign fails.
- Use stdlib sockets and `ssl` where they suffice; any external scanner is pinned by version and digest.

## Contracts and ownership

- New check script, its Make target and tests: one writer.
- Docs: same writer.

## Risks / Trade-offs

- The scan is itself observable traffic toward the node -> one run per node at a low rate, operator-triggered.
- A provider firewall can hide ports from the operator host that a filtered vantage sees -> the reference states that the check covers the operator vantage only.

## Migration Plan

Forward only; the check is opt-in per run. Rollback removes the target.

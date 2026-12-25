# 0038 — A canary outage does not stop a restored transport generation

> **Status:** Current · **Type:** decision · **Tier:** —

Status: Accepted — 2026-12-25

## Context

Transport acceptance sends one authenticated request through each frontend to one external canary URL. A new candidate must pass this request.

The restored generation had to pass the same request. When the canary was down, the candidate and the restored generation both failed. The recovery intent stayed on the node, admission refused each start, and a node that worked before the deploy went out of service. The fault was in the canary, not on the node.

## Decision

- A candidate must pass the canary request. This rule does not change.
- A restored generation that was accepted before must pass the local checks: units, loaded binaries, listeners and generation readiness. Each frontend gets its own part of the time limit. When only the canary request fails, the restore completes with the warning `canary-unverified`. Each other failure refuses.
- An unfinished device revocation keeps the strict check, because the restored state must prove that it refuses the revoked device.
- Before a deploy, an operator rollback or a geodata refresh stops an accepted generation that serves users, it checks the next canary directly from the node and through the accepted frontends. When no path answers, it refuses with `canary-unreachable` and does not change the transport.
- A device revocation skips the check before the stop, because the removal of access has priority. If the canary is down, the transport stays stopped until the canary answers and the same revocation is resumed.

## Consequences

- A canary outage delays a deploy, a rollback or a geodata refresh. It does not stop traffic, except during a device revocation.
- A restored generation can have an egress fault that the local checks do not find. The warning tells the operator to check the canary and the egress, then to run `make verify`.
- A node whose transport is stopped can still be repaired, because the check before the stop applies only to a generation that serves users.

## Alternatives

- More than one canary URL. This makes an outage less likely, but the same failure stays possible. It can be added later.
- Acceptance of a candidate without the canary. This was refused, because the canary request is the only proof of authenticated forwarding.

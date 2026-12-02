# Change: Audit node public exposure as an internet-wide scanner records it

Task ID: `SEC-1796189487243148`

## Why

A public guide from September 2026 claims that domestic filtering has used internet-wide scanning of IPv4 addresses since late 2025 and blocks addresses that run circumvention services. The signals it names are a TLS certificate with names of large unrelated sites on a small hosting address, ports used by known circumvention panels, open proxies, and exposed SSH and default web servers. It advises operators to check their addresses in a public scan index. Treat the claims as unverified; the same reports show that addresses with no probe-visible service were also blocked, so this is one mechanism among several.

The repository checks that the provider-edge and runtime listener contracts agree (`scripts/check-listener-contract.py`) and checks host hardening (`make security-verify`). No check looks at a node from outside the way a scanner does, and asking a public index would send the node address to a third party, which `SEC-1794728606515594` forbids.

## What Changes

- Add an operator-run scan of one exact node from the operator host, compared against the node's listener contract.
- Classify findings: unexpected open port, foreign certificate names, borrowed REALITY target, open proxy, public SSH banner, default web page.
- Fail on the findings that a node never needs; report the borrowed REALITY target as its own class, because it is by design until the owned-target lifetime research decides otherwise.
- Overlap: decoy hardening (`ANS-1795163402704344`) and REALITY admission (`SEC-1793385377599445`) change node behaviour; this change only observes. Address disclosure rules (`SEC-1794728606515594`) apply to the report.

## Capabilities

### New Capabilities

- `security/node-scanner-exposure-audit`: outside-in exposure check of one node against its listener contract.

### Modified Capabilities

- None.

## Impact

- Scripts: a new check script and Make target; pinned scan tooling or a stdlib implementation.
- Docs: `docs/how-to/deploy.md` acceptance section and the security reference.
- Live use is operator-authorized because it contacts a real node.

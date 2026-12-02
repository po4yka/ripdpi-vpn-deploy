# Change: Route domestic destinations outside the tunnel in emitted client profiles

Task ID: `SCR-1796189050566292`

## Why

A published ministry requirement asks large domestic platforms to detect VPN users and to report new VPN server addresses. Public reports from September to November 2026 describe blocks of the address that sources traffic toward domestic platforms, and user reports say that a node address lives longer after users route domestic resources outside the tunnel. Treat the reports as unverified public datapoints.

The sing-box payload that `scripts/client_payload.py` emits sends every destination through the `select` selector, except packages named in the per-app flags. Every domestic request from every device therefore leaves from the node's egress address. Each user has to configure split tunneling by hand, and one user who does not is enough to expose the address.

## What Changes

- Add a domestic-destination rule to the sing-box payload: an operator-pinned dataset of domestic address ranges and domain suffixes routes to `direct`, and their names resolve through a direct resolver.
- Turn the rule on by default for new profiles, with a per-device opt-out.
- Document the payload rules in the bundle reference and file the paired consumer change in the RIPDPI client repository.
- Overlap: the per-app flags (`--per-app-bypass`, `--per-app-via-tun`) keep their meaning and precedence. Server-side split-hop (`OPS-1796187101182362`) protects the client-facing address; this change reduces how often any egress address is exposed. Both are needed.

## Capabilities

### New Capabilities

- `clients/domestic-direct-routing`: domestic-destination routing in emitted client profiles.

### Modified Capabilities

- None.

## Impact

- Scripts: `scripts/client_payload.py`, `scripts/emit-bundle.sh` options, `scripts/validate-bundle.py` if payload validation changes.
- Contract: `docs/reference/ripdpi-bundle.md`; `contract/ripdpi-bundle.schema.json` only if the payload shape needs a new field.
- Cross-repository: the RIPDPI client must apply the payload rules; linked by qualified ID.
- Operator input: a pinned dataset reference in the operator configuration, not in the repository.

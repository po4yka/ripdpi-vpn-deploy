# Change: Serve the payload probe from a dedicated operator origin

Task ID: `ANS-1795975692822275`

## Why

Commit 9923176f2 made every protocol-liveness probe, the direct control included, POST an exact `bulk_bytes` body to `probe_url`, and the liveness schema now requires `probe_url` to end in `/__throttle_probe` with `expected_status: 200`. The promotion proof of every ordinary deploy runs these probes, so no production node can be deployed from `main` until an operator-owned HTTPS origin serves `scripts/serve-payload-probe.py`. The repository ships the canary script and a runbook that says to place it behind "an existing operator HTTPS reverse proxy", but no host, role or playbook provides that proxy. The watchdog bulk canary (`watchdog_secrets.reality_probe_bulk_url`) needs the same origin.

The origin cannot run on a VPN node: the direct control also reaches it, so a node under test that hosts its own origin hides an address block, an ordinary node deploy needs an origin before it can install one, and a fleet-wide echo path on the cover sites adds a probeable signature. The egress node is Tailnet-only and holds the management relay. A small dedicated host has none of these couplings.

## What Changes

- New Ansible role `payload_origin`: installs pinned nginx and certbot, the canary script as a hardened loopback systemd service, an HTTP-01 ACME certificate with nginx reload on renewal, and an nginx site that forwards only `/__throttle_probe` (GET, HEAD, POST, query and body unchanged, no compression, no caching, bounded body, rate and time) and answers 404 for every other path.
- New playbook `ansible/playbooks/payload-origin.yml`: converges one exact non-VPN host with baseline, the strict guest firewall (public TCP 80 and 443 from a fixed listener contract, SSH and management only over the Tailnet), Tailnet management with `tag:payload-origin`, and the role.
- Runbook `docs/how-to/payload-origin.md`: Hetzner environment tfvars (`public_listeners` exactly TCP 443 and TCP 80), A/AAAA records in the root that serves the chosen zone, bootstrap, converge, `make probe-payload-throttle` acceptance, and how to set `probe_url` and `reality_probe_bulk_url`.
- No Terraform source change: the Hetzner root already accepts named listeners; the environment tfvars and DNS records live in the ops repository.

## Capabilities

### New Capabilities

- `network/payload-origin`: the dedicated payload probe origin host, its exposed surface, TLS, request bounds and acceptance.

### Modified Capabilities

- None.

## Impact

- Ansible: new role and playbook, syntax check in `make validate`, Molecule scenario in CI.
- Terraform: none in this repository; one Hetzner environment (`ENV=prod`, the shared bootstrap scripts admit an inventory section `payload-origin` paired with provider `hetzner`) and DNS records in the ops repository.
- Tailnet policy (ops repository): a `tag:payload-origin` owner and an operator SSH grant.
- Contracts: none changed; the origin satisfies the existing `contract/protocol-liveness.schema.json` `probe_url` pattern and the `docs/how-to/payload-throttle.md` endpoint contract.
- Cost: one small VPS.

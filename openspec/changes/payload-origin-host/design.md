## Context

See `proposal.md`. The canary (`scripts/serve-payload-probe.py`, content algorithm in `scripts/payload_probe_content.py`) exists and is tested; it binds loopback and expects an HTTPS reverse proxy in front. The promotion sentinels are cloud nodes (node-c probes node-a, node-a probes node-b and node-c); each probe's direct control and its tunnel exit both reach `probe_url`. `scripts/vpn-protocol-liveness.py` requires an HTTPS hostname on port 443 for the AmneziaWG probe. The nearest precedent is the egress node: a non-VPN host converged by its own playbook (`ansible/playbooks/egress-proxy.yml`) with baseline, strict firewall, Tailnet management and one small role.

## Goals / Non-Goals

- Goal: one reproducible, disposable host that serves `https://<name>/__throttle_probe` with a publicly trusted certificate, reachable from every node exit and every sentinel.
- Goal: a runbook that takes the operator from tfvars to a verified `probe_url`.
- Non-goal: the second independent origin that the RIPDPI `payload_failover` policy requires; a second host reuses this playbook with another name.
- Non-goal: Terraform source changes, monitoring of the origin, or changes to the liveness or watchdog contracts.

## Decisions

- Dedicated host on Hetzner (owner decision 2026-11-29). Rejected: the cover sites of the VPN nodes (the direct control would test the node under test, the deploy needs the origin first, and an echo path becomes a fleet signature), the egress node (Tailnet-only management relay), and the observer (holds alerting credentials). Hetzner runs no production node, so the origin does not share a provider with any node.
- nginx in front, not a public bind of the Python script: TLS, request size, rate and timeouts stay in a standard server; the script keeps its loopback default.
- certbot HTTP-01 with a webroot served by the same nginx; renewal through the packaged `certbot.timer` and a deploy hook that reloads nginx. Rejected: DNS-01, which would put a DNS API credential on the host. Molecule disables issuance and supplies a self-signed certificate at variable paths.
- Exact `location = /__throttle_probe`, `proxy_pass` without a URI so the request line passes unchanged, `gzip off`, no proxy cache, request and response buffering left on as the liveness reference requires, `client_max_body_size 1m`, and a per-address `limit_req`. Other paths `return 404`.
- Fixed listener contract in the playbook (`payload-origin-https` TCP 443, `payload-origin-http` TCP 80) that the firewall role renders; the ops tfvars must carry the same `public_listeners`.
- Management only over the Tailnet with a dedicated `tag:payload-origin`, so the origin gets no grant that a VPN node tag carries.
- Packages pinned to exact Debian 13 versions, as the egress role pins squid.

## Contracts and ownership

- Ansible: `ansible/roles/payload_origin/` (tasks, defaults, handlers, templates, meta, Molecule, `CLAUDE.md`), `ansible/playbooks/payload-origin.yml`, `Makefile` syntax check, `tests/unit/test_payload_origin.py`, render snapshots.
- Scripts: the enrollment chain (`scripts/fleet_inspection.py`, `bootstrap-tailnet.py`, `install-sshd-recovery.py`, `ssh-ownership.py`) admits the inventory section `payload-origin` only with provider `hetzner`, `env=prod` and build environment `prod`, as it admits `egress` only with `egress-proxy`; tests extend the existing pairing cases.
- Docs: `docs/how-to/payload-origin.md`, links from `docs/how-to/payload-throttle.md` and `docs/reference/protocol-liveness.md`, `docs/README.md`, `docs/reference/testing.md`.
- Ops repository (live phase): `config/tfvars/hetzner/prod.tfvars`, A/AAAA records in the root that serves the chosen zone (Vultr DNS or Porkbun), Tailnet policy tag and grant, inventory group `payload-origin`.
- Unchanged contracts: `contract/protocol-liveness.schema.json`, `secrets/schema.json` (`reality_probe_bulk_url`).

## Risks / Trade-offs

- The origin is a single point of failure for promotion proofs → an outage yields `error`/`unknown`, which inhibits rotation rather than causing it; recreate from git; a second origin is a follow-up.
- Pinned packages stop installing after a Debian security update → fresh installs fail closed; bump the pin through review.
- Public echo endpoint can be used to pull bandwidth → per-address rate limit, 1 MiB cap and the canary's four workers bound it.
- Source addresses of the probing nodes are visible to the origin's hoster → accepted; the origin holds no node identity and its name is unrelated to the cover sites.

## Migration Plan

Forward: merge the source, apply the Hetzner environment and DNS from the ops repository, enroll the host in the Tailnet with `tag:payload-origin`, run the playbook in check mode and then for real, accept with `make probe-payload-throttle HOST=<name> UPLOAD=1`, then set `probe_url` (and optionally `reality_probe_bulk_url`) in the private promotion configs. Rollback: point the configs elsewhere and destroy the environment; nothing on the VPN nodes depends on the host's state. No compatibility break.

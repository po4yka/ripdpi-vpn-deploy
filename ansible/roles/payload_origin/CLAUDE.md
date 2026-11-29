# role: payload_origin — dedicated HTTPS origin for the payload probe

## Design decisions

The origin serves `scripts/serve-payload-probe.py` for protocol-liveness `probe_url`, the watchdog bulk canary (`watchdog_secrets.reality_probe_bulk_url`) and `make probe-payload-throttle`. It runs on its own host, never on a VPN node: the liveness direct control also reaches `probe_url`, so an origin on the node under test would hide an address block, and an ordinary node deploy needs the origin before it can install one (see `openspec/changes/payload-origin-host/design.md`).

The role copies the canary and `payload_probe_content.py` from the reviewed checkout into one root-owned directory and runs them as a `DynamicUser` unit on loopback with no capabilities and `IPAddressDeny=any` except localhost. The interpreter runs with `-s -E`, not `-I`: `-I` drops the script directory from `sys.path`, and the canary imports its content module from there.

nginx forwards only `location = /__throttle_probe`, with `proxy_pass` and no URI part so the request line and query pass unchanged. `gzip off` and no proxy cache keep the exact bytes; request and response buffering stay on, as `docs/reference/protocol-liveness.md` requires, so the canary's four workers and ten-second deadline bound only the loopback leg; `proxy_set_header Accept-Encoding ""` keeps the upstream identity-encoded. `limit_except GET POST` (HEAD is implied) refuses other methods with 403 before the canary. Every other path returns 404; port 80 serves only the ACME webroot and a redirect to the configured name.

The site renders in two passes in one run: without a certificate only the port-80 server exists, nginx reloads, certbot issues over HTTP-01 (`creates:` the certificate, so a rerun issues nothing), then the HTTPS server renders. Renewal is the packaged `certbot.timer`; the deploy hook reloads nginx. `payload_origin_acme: false` and the certificate path variables let Molecule supply a self-signed certificate.

The firewall opens nothing from this role. `ansible/playbooks/payload-origin.yml` sets a fixed `public_listener_contract` (TCP 443 and TCP 80), the strict egress policy and Tailnet management with exactly `tag:payload-origin`; `tests/unit/test_payload_origin.py` guards those gates and the role's input admission.

## What's done well

- Molecule proves the round trip byte for byte with an independent content implementation, plus 400, 403, 404, 413, the redirect, no `Content-Encoding` under `Accept-Encoding: gzip`, the loopback-only canary and idempotence.
- The host holds no fleet secret; recreating it from git, the ops tfvars and DNS restores the same `probe_url`.

## Pitfalls

- Bumping `payload_origin_nginx_version` or `payload_origin_certbot_version` needs the exact Debian 13 string (`apt-cache policy nginx certbot`); `nginx-common` shares the nginx version. A superseded pin fails the install closed.
- The canary has four workers and drops connections beyond them, so nginx answers 502 under a burst above four concurrent probes. Promotion and operator probes stay below that; raise the canary's limit in the script, not here.
- A failed `nginx -t` after the HTTPS render restores the backup of the last good site before the play stops, so a later restart or the renewal hook never loads a refused file. A first `--check` run on a fresh host only plans the package install and skips the tasks that write into package directories (`_payload_origin_planned_only`).
- A POST whose `Content-Length` differs from `?bytes=N` makes the canary answer 400 and close before it reads the body; for a large body nginx can see the reset and answer 502 instead. Only a malformed client sees the difference.
- The playbook keeps the firewall's public SSH accept for `allowed_ssh_cidrs`; restore the documentation placeholder after enrollment, as the runbook says, so SSH stays on the Tailnet.
- Molecule cannot prove issuance: HTTP-01 needs public DNS and TCP 80. The live acceptance is `make probe-payload-throttle HOST=<name> UPLOAD=1` from the operator machine (`docs/how-to/payload-origin.md`).

## Purpose

Define the dedicated operator-owned HTTPS origin that serves the canonical payload probe for protocol-liveness, the watchdog bulk canary and `make probe-payload-throttle`: what it exposes, how it handles requests, and how it is managed and accepted.

## ADDED Requirements

### Requirement: REQ-PAYLOAD-ORIGIN-ONLY-PROBE — Only the probe path reaches the canary

The origin MUST forward only the exact path `/__throttle_probe` with methods GET, HEAD and POST to the loopback canary, with the query string and request body unchanged. Every other path MUST receive an ordinary HTTP 404, and other methods on the probe path MUST be refused without reaching the canary.

#### Scenario: Canonical round trip

- **WHEN** a client POSTs the canonical 131072-byte body to `https://<origin>/__throttle_probe?bytes=131072`
- **THEN** the origin answers 200 with exactly the same 131072 canonical bytes

#### Scenario: Other path

- **WHEN** a client requests `https://<origin>/` or `/__throttle_probe/x`
- **THEN** the origin answers 404 and the canary sees no request

#### Scenario: Wrong body

- **WHEN** a client POSTs a body that differs from the canonical content
- **THEN** the origin answers 400

### Requirement: REQ-PAYLOAD-ORIGIN-UNTRANSFORMED — Responses are not compressed or cached

The origin MUST NOT compress or cache probe responses; it keeps nginx request and response buffering on so the canary's deadline bounds only the loopback leg. A request that offers `Accept-Encoding: gzip` MUST receive an identity-encoded body of the exact requested length with `Cache-Control: no-store`.

#### Scenario: Client offers gzip

- **WHEN** a GET with `Accept-Encoding: gzip` requests 65536 bytes
- **THEN** the response has no `Content-Encoding` header and carries 65536 canonical bytes

### Requirement: REQ-PAYLOAD-ORIGIN-BOUNDED — Work per client is bounded

The origin MUST bound request bodies to the canary maximum (1 MiB), bound request rate per source address, and keep the canary's own deadline and worker limit. The canary MUST listen on loopback only and run without privileges, capabilities or write access outside its runtime.

#### Scenario: Oversized body

- **WHEN** a client POSTs more than 1 MiB
- **THEN** nginx answers 413 without forwarding the body

#### Scenario: Canary port from outside

- **WHEN** the canary port is probed on a public address
- **THEN** there is no listener

### Requirement: REQ-PAYLOAD-ORIGIN-TLS — Public TLS uses an ordinary verified certificate

The origin MUST serve TCP 443 on IPv4 and IPv6 with a publicly trusted certificate for its DNS name, obtained and renewed over HTTP-01 on TCP 80, and MUST reload nginx after renewal. TCP 80 MUST serve only the ACME challenge path and a redirect.

#### Scenario: Verified client

- **WHEN** `make probe-payload-throttle HOST=<origin> UPLOAD=1` runs with ordinary TLS verification
- **THEN** every ladder step completes and the verdict is `ok`

#### Scenario: First converge without DNS

- **WHEN** the DNS name does not resolve to the host and no certificate exists
- **THEN** certbot fails, the converge stops, and no HTTPS site is published

### Requirement: REQ-PAYLOAD-ORIGIN-SURFACE — The host exposes nothing else

The playbook MUST converge exactly one host that holds no VPN role. The guest firewall MUST admit public inbound traffic only on TCP 80 and 443, from a fixed listener contract, plus SSH from the Tailnet and from `allowed_ssh_cidrs`, which the runbook sets back to the documentation placeholder after enrollment. The playbook MUST require the Tailnet tag `tag:payload-origin` before any host change, and MUST refuse a host that holds VPN transport state.

#### Scenario: VPN node selected

- **WHEN** the playbook targets a host with an Xray, Hysteria, AmneziaWG or XHTTP unit
- **THEN** it fails before baseline runs

#### Scenario: Wrong Tailnet tag

- **WHEN** the host carries a tag other than exactly `tag:payload-origin`
- **THEN** it fails before baseline runs

### Requirement: REQ-PAYLOAD-ORIGIN-NO-SECRETS — The origin holds no fleet secret

The origin MUST hold no VPN credential, SOPS document or client material. Its only private state is the ACME account and certificate key. Losing the host MUST be recoverable by recreating it from git, the ops tfvars and DNS.

#### Scenario: Host recreated

- **WHEN** the host is destroyed and recreated with the same DNS name
- **THEN** the playbook issues a new certificate and the probe URL works unchanged

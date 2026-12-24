# security/traffic-metadata-and-decoy-identity Specification

Covers: `ansible/roles/xray/*`, `ansible/roles/reality-self-steal/*`, `ansible/roles/nginx-xhttp/*`

## Purpose
Keep per-device traffic metadata off the node by default and remove the fleet-wide fingerprints that a public repository and a borrowed TLS identity create.

## Requirements

### Requirement: REQ-TMD-NO-LEDGER — No per-connection transport metadata by default

The rendered Xray frontend configuration MUST set `log.access` to `none` unless `vpn.enable_policy_ratelimit` is true, and the Hysteria service unit MUST set `HYSTERIA_LOG_LEVEL=error`, so that neither device identity, client address nor destination name is written per connection. The `warn` level is not sufficient: Hysteria writes a failed TCP request at that level with the client address, the user identifier and the requested address.

#### Scenario: Default family profile

- **WHEN** a profile with `enable_policy_ratelimit: false` is rendered
- **THEN** the Xray configuration contains `"access": "none"` and the Hysteria unit carries `Environment=HYSTERIA_LOG_LEVEL=error`.

#### Scenario: Policy rate-limiter enabled

- **WHEN** `vpn.enable_policy_ratelimit` is true
- **THEN** the Xray access log path is rendered so the daemon can tail it.

### Requirement: REQ-TMD-OWNED-DECOY — Production decoy content is operator-owned

The nginx-xhttp role MUST publish the static site from `nginx_xhttp_public_site_dir` when it is set, retiring the bundled pages that the operator tree does not provide, and MUST refuse convergence on a production host (inventory `env` or `vpn_build_environment` is `prod`) when that variable is empty. The committed secrets example MUST carry a `REPLACE_WITH_` placeholder for `xray.xhttp_path`.

#### Scenario: Production host without an operator tree

- **WHEN** `env` is `prod` and `nginx_xhttp_public_site_dir` is empty
- **THEN** the role fails before any host mutation and names the variable.

#### Scenario: Operator tree supplied

- **WHEN** `nginx_xhttp_public_site_dir` names a site bundle whose `site/` directory contains `index.html` and `404.html`
- **THEN** every regular file below `site/`, except hidden paths other than `.well-known`, is published at the same relative path under `/var/www/public-site` and the bundled pages it does not contain are removed in the same transaction.

#### Scenario: Example path

- **WHEN** strict secrets validation runs on a document that still carries the example `xhttp_path`
- **THEN** validation refuses the unfilled placeholder.

### Requirement: REQ-TMD-PROBE-CONSISTENT — XHTTP errors look like the decoy

Both direct XHTTP locations MUST intercept upstream responses with status 400, 401, 403, 404, 405, 408, 409, 413, 429, 500, 501, 502, 503 or 504 and answer with HTTP 404 and the decoy's `404.html` body.

#### Scenario: Probe while Xray is down

- **WHEN** a client requests the XHTTP path while the loopback upstream is unreachable
- **THEN** nginx returns status 404 with the site's own error page, not a 502 page.

### Requirement: REQ-TMD-REALITY-CONSISTENCY — REALITY identity is checked for consistency

`reality_target_validation.py` MUST negotiate the TLS probe with X25519 only and report `x25519_unavailable` when the target cannot, MUST report `owned_name_resolution` in `owned-public` mode as `matches`, `elsewhere` or `unresolved` against the public endpoint's addresses (`not_applicable` for a borrowed target, which fails that comparison by construction), and the self-steal role MUST refuse a hostname shared with nginx-xhttp unless both roles carry the same certificate.

#### Scenario: Owned name that resolves elsewhere

- **WHEN** the owned name resolves to addresses disjoint from the public endpoint's
- **THEN** the report carries `owned_name_resolution: elsewhere`; no name or address is printed.

#### Scenario: Shared hostname with distinct certificates

- **WHEN** `reality_self_steal.server_name` equals `nginx_xhttp.server_name` and the PEM certificates differ while both roles are enabled
- **THEN** the self-steal role fails before host mutation.

### Requirement: REQ-TMD-CLIENT-CADENCE — Bounded client latency probing

Every emitted client document, the standard sing-box artifact and the RIPDPI bundle alike, MUST use a 30-minute `urltest` interval on its `auto` outbound. The bundle contract examples that hold an `auto` outbound MUST carry that interval, so that the client's vendored copies stay byte-identical.

#### Scenario: Standard artifact

- **WHEN** a sing-box document is emitted with at least one proxy outbound
- **THEN** its `auto` outbound has `interval` equal to `30m`.

#### Scenario: RIPDPI bundle

- **WHEN** a RIPDPI bundle is emitted with at least one proxy outbound
- **THEN** its `auto` outbound has `interval` equal to `30m`
- **AND** the document stays byte-identical to the contract example that the client vendors.

### Requirement: REQ-TMD-DECOY-LOG-ANON — Decoy access logs carry no client identity

The rendered nginx-xhttp primary and fallback vhosts and the rendered reality-self-steal vhost MUST write their access logs through a named `log_format` whose layout references no client address (`$remote_addr`, `$binary_remote_addr`, `$realip_remote_addr`, `$proxy_protocol_addr`, `$http_x_forwarded_for`), no `$remote_user`, no `$http_referer` and no `$http_user_agent`, and MUST NOT use nginx's default `combined` format for any enabled access log.

#### Scenario: Primary and fallback public vhosts

- **WHEN** the nginx-xhttp site template is rendered with `fallback_enabled: true`
- **THEN** both `access_log /var/log/nginx/vpn-xhttp*.access.log` directives name the role's anonymous format and that format's layout contains none of the listed variables.

#### Scenario: Loopback self-steal vhost

- **WHEN** the reality-self-steal site template is rendered
- **THEN** `access_log /var/log/nginx/reality-self-steal.access.log` names the role's anonymous format with the same property.

#### Scenario: Transport and bearer surfaces stay silent

- **WHEN** the nginx-xhttp template is rendered with and without the fallback host
- **THEN** every `access_log` directive is either `off` or names `vpn_public`; no directive falls back to the default format.

#### Scenario: Both roles on one host

- **WHEN** nginx-xhttp and reality-self-steal are both enabled on a node
- **THEN** the two site files declare differently named formats, so `nginx -t` accepts the combined configuration.

### Requirement: REQ-TMD-DECOY-LOG-STATUS-FIELD — Status consumers keep reading the anonymous format

The `vpn_public` and `vpn_self_steal` formats MUST keep the `combined` field layout, with the removed fields replaced by `-` placeholders, so that the quoted request field and `$status` stay adjacent and `$status` remains the ninth whitespace-separated field of a well-formed request line. The watchdog `nginx_403_spike` detector MUST count a 403 line written in that format.

#### Scenario: Watchdog counts a 403 in the anonymous format

- **WHEN** the detector's `awk` program from the rendered `vpn-watchdog.sh` runs over lines produced by the rendered nginx-xhttp format with statuses 403, 200 and 403
- **THEN** it reports 2.

#### Scenario: Native endpoint check still matches the request line

- **WHEN** a request is logged by the rendered vhost
- **THEN** a `vpn_public` line contains `"<method> - <protocol>" <status>` without the request path, and a `vpn_self_steal` line contains `"<method> <path> <protocol>" <status>`.

### Requirement: REQ-TMD-NGINX-LOG-RETENTION — Bounded nginx log retention

The monitoring role's `/etc/logrotate.d/nginx` policy MUST rotate `/var/log/nginx/*.log` daily and keep at most 7 rotations.

#### Scenario: Rendered policy

- **WHEN** `logrotate-nginx.j2` is rendered with the default variables
- **THEN** the stanza contains `daily` and `rotate 7` and still covers `/var/log/nginx/*.log` as the single owner.

#### Scenario: Rollback

- **WHEN** the change is reverted and the roles redeploy
- **THEN** the previous site files and logrotate policy are restored through the same transactions; already written anonymous lines remain readable by the status-field consumers.

### Requirement: REQ-TMD-SELF-STEAL-OWNED-DECOY — The self-steal site is operator-owned on production

The self-steal role MUST publish its static site from `reality_self_steal_public_site_dir` when that variable is set, and MUST remove bundled pages that the operator tree does not provide. It MUST refuse convergence on a production host (inventory `env` or `vpn_build_environment` is `prod`) when the variable is empty.

#### Scenario: Production host without an operator tree

- **WHEN** `env` is `prod`, self-steal is enabled and `reality_self_steal_public_site_dir` is empty
- **THEN** the role fails before it changes the host and names the variable

#### Scenario: Operator tree supplied

- **WHEN** the variable names a site bundle whose `site/` directory contains `index.html` and `404.html`
- **THEN** the files below `site/` are published and no bundled page stays on the host

#### Scenario: Non-production host

- **WHEN** `env` is not `prod` and the variable is empty
- **THEN** the role publishes the bundled site

### Requirement: REQ-TMD-SINGLE-IDENTITY — One TLS identity for each public address on production

On a production host (inventory `env` or `vpn_build_environment` is `prod`), the transport preflight MUST refuse a borrowed REALITY target when Hysteria or nginx-xhttp is enabled on the same address, on any port, or when the operator recorded `reality_target_network: different_asn`, unless `tls_identity_exception` records a non-empty reason. The preflight MUST NOT contact a lookup service.

#### Scenario: Borrowed target beside Hysteria on UDP/443

- **WHEN** `env` is `prod`, REALITY uses a borrowed target, Hysteria listens on UDP/443 of the same address, and no exception is recorded
- **THEN** preflight fails before any host mutation, names the two listeners and names the three ways to pass

#### Scenario: Borrowed target on a named production workspace

- **WHEN** `env` is the workspace name, `vpn_build_environment` is `prod`, REALITY uses a borrowed target, Hysteria listens on UDP/443 of the same address, and no exception is recorded
- **THEN** preflight fails before any host mutation

#### Scenario: Borrowed target recorded in a different network

- **WHEN** `env` is `prod`, REALITY uses a borrowed target without another listener, and `reality_target_network` is `different_asn`
- **THEN** preflight fails before any host mutation

#### Scenario: Borrowed target without a recorded network

- **WHEN** `env` is `prod`, REALITY uses a borrowed target without another listener, and `reality_target_network` is empty, `unknown` or `same_asn`
- **THEN** preflight passes

#### Scenario: Self-steal beside the operator listeners

- **WHEN** self-steal is enabled and Hysteria and nginx-xhttp are enabled
- **THEN** preflight passes, because every listener presents an operator-owned name

#### Scenario: Non-production host

- **WHEN** `env` is not `prod`
- **THEN** preflight passes for every layout

#### Scenario: Recorded exception

- **WHEN** `tls_identity_exception` holds a reason
- **THEN** preflight passes and the node manifest records that an exception is active, without the reason text

### Requirement: REQ-TMD-PORT-80-DECOY — Port 80 behaves like the decoy site

A port 80 server MUST NOT redirect to a port other than 443. When the HTTPS port of a configured name is not 443, port 80 MUST serve the decoy site for that name. A request whose Host is not a configured server name MUST receive the decoy `404.html` with status 404. These rules apply to the primary name, a distinct fallback name and the managed-TLS port 80 server.

#### Scenario: Non-443 XHTTP port

- **WHEN** the XHTTP public port is 8443 and a client requests `/` on port 80 with the configured Host
- **THEN** nginx returns the decoy index with status 200 and no `Location` header

#### Scenario: Unknown Host

- **WHEN** a client requests port 80 with the node address as Host
- **THEN** nginx returns status 404 with the decoy error page

#### Scenario: XHTTP on 443

- **WHEN** the XHTTP public port is 443
- **THEN** port 80 redirects the configured Host to `https://` with no port

## Purpose

Make the repository nginx TLS profiles select the hybrid X25519MLKEM768 group for every client that offers it, so that recorded sessions stay safe after a break of X25519, while classical clients still connect.

## ADDED Requirements

### Requirement: REQ-PQ-NGINX-HYBRID-FIRST — Hybrid group first on OpenSSL 3.5

On a node whose OpenSSL is 3.5 or later, the `nginx-xhttp`, `reality-self-steal` and `subscription-host` profiles MUST render `ssl_ecdh_curve X25519MLKEM768:X25519:prime256v1:secp384r1`.

#### Scenario: hybrid client on OpenSSL 3.5

- **WHEN** a client that offers X25519MLKEM768 and X25519 connects to a profile on OpenSSL 3.5
- **THEN** the server selects X25519MLKEM768

#### Scenario: classical client on OpenSSL 3.5

- **WHEN** a client that offers only X25519 connects to the same profile
- **THEN** the handshake completes with X25519

### Requirement: REQ-PQ-NGINX-CLASSICAL-FALLBACK — Classical list on older OpenSSL

On a node whose OpenSSL is older than 3.5, the three profiles MUST render the classical list `X25519:prime256v1:secp384r1`, and `nginx -t` MUST pass.

#### Scenario: Ubuntu 24.04 node

- **WHEN** a profile renders on Ubuntu 24.04 with OpenSSL 3.0
- **THEN** the rendered list names no hybrid group and the configuration test passes

### Requirement: REQ-PQ-NGINX-DEBIAN-TLS — Managed public TLS on Debian 13

The managed public TLS platform gate MUST admit Debian 13 with a pinned Certbot package, in addition to Ubuntu 24.04.

#### Scenario: Debian 13 node with managed TLS

- **WHEN** `nginx-xhttp` prepares managed public TLS on Debian 13
- **THEN** the gate passes, the pinned Certbot package installs, and the certificate key type stays ECDSA P-256

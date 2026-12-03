# Change: Offer X25519MLKEM768 first in the nginx TLS profiles on OpenSSL 3.5

Task ID: `ANS-1796295992948470`

## Why

Three nginx profiles pin `ssl_ecdh_curve X25519:prime256v1:secp384r1`: P1 XHTTP (`nginx-xhttp`), the REALITY self-steal site (`reality-self-steal`) and the subscription host (`subscription-host`). The local lab of SEC-1796287450681858 showed that the P1 profile never selects the hybrid group, even when the client offers it. A recording adversary can therefore decrypt these sessions later after a break of X25519.

The subscription host has the highest exposure in the inventory: one recorded fetch holds per-device credentials, including the AmneziaWG preshared key and REALITY parameters. The self-steal site is also the REALITY target of its node, and an authenticated P0 session selects the same group as its target, so this change also makes those P0 sessions hybrid.

The same lab showed that OpenSSL 3.5 accepts the list `X25519MLKEM768:X25519:prime256v1:secp384r1`, selects the hybrid group for a client that offers it, and still selects X25519 for a classical client. OpenSSL 3.0 on Ubuntu 24.04 refuses a hybrid group name. Large ordinary sites already offer the hybrid group, so its absence can become a fingerprint of these profiles.

## What Changes

- The three profiles render the hybrid-first group list when the node's OpenSSL accepts it, and the current classical list otherwise.
- Managed public TLS (Certbot) is qualified on Debian 13, where OpenSSL 3.5 is the distribution package. Ubuntu 24.04 stays qualified with the classical list.
- The `nginx-xhttp` folder note drops the rule that forbids a hybrid group name and records the version condition instead.

## Capabilities

### New Capabilities

- `security/pq-tls-key-agreement`: hybrid-first TLS key agreement for the repository nginx profiles, with a classical fallback on older OpenSSL.

### Modified Capabilities

- None.

## Impact

- Ansible: `ansible/roles/nginx-xhttp/` (template, TLS platform gate, Certbot package pin), `ansible/roles/reality-self-steal/`, `ansible/roles/subscription-host/`.
- Tests: the render snapshots under `tests/snapshot/golden/`, `tests/unit/test_reality_self_steal.py`, `tests/unit/test_public_site_contract.py`, and the Molecule scenarios of the three roles.
- Clients: no contract change. Clients that offer the hybrid group get it; others keep X25519.

# Post-quantum key agreement inventory — 2026-12-03

> **Status:** Research · **Type:** research · **Tier:** — · **Reviewed:** 2026-12-03

This page records, for each layer that carries traffic or secrets, the key agreement and authentication algorithms in use, where the repository sets them, and how a record-now, decrypt-later adversary is exposed. It is not normative and changes no default. Each migration goes through its own task. Task: SEC-1796287450681858. Later changes: the cascade roles were removed on 2026-12-22 ([decision 0004](../decisions/0004-geoip-split-cascade.md)), and the SOPS documents of the operator kit and the ops repository moved to a hybrid recipient. Task IDs and the `docs/tasks/` path refer to the removed task tracker; its records are in Git history at `1b55dc26b65c`, and [the backlog](../backlog.md) holds the open items.

## Why now

On 2026-12-02 the NSA advised national security system owners to move to post-quantum cryptography immediately, after AI-assisted findings that affect some cryptography in current use. The joint ONCD, NSA and CISA statement of the same day assesses no immediate and widespread threat. Vendor comments point to RSA and elliptic-curve cryptography. An adversary that records traffic or ciphertext now can therefore have a shorter horizon than the quantum timeline assumed. A hybrid exchange (X25519 with ML-KEM-768) stays secure while one of its two parts holds, so it is the target shape.

## Scope and evidence labels

- **Measured**: observed on 2026-12-03 in a local loopback lab with the pinned binaries and the rendered settings. No packet left the workstation. The method and limits are in the execution record `docs/tasks/work/SEC-1796287450681858.md`.
- **Read from configuration**: taken from a template, a default or a pin in this repository at commit `ef15c852`.
- **Not checked**: named, with what is missing.

Key agreement decides what a recording adversary can decrypt later. Signatures and authentication keys decide only who an active attacker can impersonate after a break, so they rank lower. A symmetric layer is as safe as the channel that delivered its key.

Out of scope: loopback and network-namespace hops inside one node (the transport egress normalizer, private gateways, DNS-Morph bridge), because they do not cross a network.

## Inventory

| Layer | Key agreement | Authentication | Set in | Evidence | Exposure |
|---|---|---|---|---|---|
| P0 VLESS + REALITY + Vision | The group that the REALITY target selects: X25519MLKEM768 when the target and the client both support it, otherwise X25519. VLESS Encryption is off (`decryption: "none"`). | REALITY X25519 static key; its public key is in every client configuration | `ansible/roles/xray/`, `docs/decisions/0006-pq-reality-adoption.md` (HOLD) | Measured | Depends on the target. A break of X25519 also gives the REALITY private key from the public key. |
| P1 nginx XHTTP | X25519, P-256 or P-384; never the hybrid group | ECDSA P-256 certificate from Certbot 2.9.0 defaults | `ansible/roles/nginx-xhttp/templates/site.conf.j2:50`, `ansible/roles/nginx-xhttp/tasks/tls-prepare.yml:25` | Measured | Every session is classical. |
| REALITY self-steal site | X25519, P-256 or P-384 | ECDSA certificate | `ansible/roles/reality-self-steal/templates/site.conf.j2:18` | Read from configuration | Every session is classical. |
| Subscription host | X25519, P-256 or P-384 | ECDSA certificate | `ansible/roles/subscription-host/templates/subscription.conf.j2:30` | Read from configuration | Highest: a recorded fetch holds per-device credentials, including the AmneziaWG preshared key and REALITY parameters. |
| P2 Hysteria2 `v2.13.0-go1.27.3` | Go `crypto/tls` default: X25519MLKEM768 when the client offers it | Certificate shared with P1; optional ECH key | `ansible/roles/hysteria/defaults/main.yml:22` | Measured with the official client | Hybrid with the official client. The sing-box and RIPDPI clients were not measured. The ECH key type was not checked. |
| AmneziaWG `awg0` | Noise IK with Curve25519, plus a preshared key for every peer | Curve25519 static keys | `ansible/roles/amneziawg/templates/awg0.conf.j2:28` | Read from configuration | Low while the preshared key stays secret; it is delivered through the subscription host. |
| Cascade ingress and egress tunnels | WireGuard Curve25519; preshared key optional, empty by default | Curve25519 static keys | `ansible/roles/cascade-ingress/defaults/main.yml:36`, `ansible/roles/cascade-egress/defaults/main.yml:15` | Read from configuration | Classical when the preshared key is empty. |
| Split-hop tunnel | WireGuard Curve25519; preshared key optional, empty by default | Curve25519 static keys | `ansible/roles/split-hop-egress/defaults/main.yml:66` | Read from configuration | Classical when the preshared key is empty. |
| Snell (sing-box `v1.14.3`) | No public-key exchange; keys derive from the preshared secret | Preshared secret | `ansible/roles/snell/defaults/main.yml:3` | Read from configuration; the protocol property was not tested | Depends only on how the secret was delivered. |
| Naive (Caddy with forwardproxy) | Caddy and Go `crypto/tls` defaults | Certificate | `ansible/roles/naive/defaults/main.yml:6` | Not checked: the Go version of the build | Unknown. |
| WARP outbound | Defined by the vendor package | Vendor registration | `ansible/roles/warp-outbound/defaults/main.yml` | Not checked | Unknown; vendor-owned. |
| SSH management | `sntrup761x25519-sha512@openssh.com` hybrid first, Curve25519 fallback | `ssh-ed25519` host and user keys | `ansible/roles/baseline/templates/sshd_config.d-hardening.conf.j2:30`, `terraform/shared/bootstrap-ssh-seed.py:36` | Measured | Hybrid. Ansible pushes secrets over this channel. |
| Tailnet management (Tailscale `1.104.4`) | WireGuard Curve25519 without a preshared key | Node keys; Tailnet Lock signatures | `ansible/roles/tailnet-management/defaults/main.yml:5` | Read from configuration | Classical; SSH inside the Tailnet adds the hybrid layer. |
| Observability ingress, CDN front, payload origin | OpenSSL defaults, no group pin: X25519MLKEM768 first on OpenSSL 3.5 (Debian 13), X25519 on OpenSSL 3.0 (Ubuntu 24.04) | Private or public certificates | `ansible/roles/observability_control_plane/templates/observability-remote-write.conf.j2:20`, `ansible/roles/cdn-front/templates/cdn-front.conf.j2:19`, `ansible/roles/payload_origin/templates/payload-origin.conf.j2:31` | Read from configuration | Follows the node operating system. |
| SOPS documents and age files | age X25519 recipients | — | `.github/actions/install-sops-age/action.yml` (SOPS 3.13.3, age 1.3.2) | Measured | Every secret at rest, and every symmetric layer below, depends on it. |
| OpenTofu state and saved plans | Symmetric: `pbkdf2` and `aes_gcm` with a passphrase | — | `terraform/ops/egress-proxy/state.tf:8` and the other roots | Read from configuration | Not affected by itself; the passphrase is a SOPS document. |
| Node backups (restic) | Symmetric repository encryption with a password | — | `ansible/roles/backup/defaults/main.yml:9` | Read from configuration | Not affected by itself; the password is a SOPS secret. |

## Observations

- The weak links are classical channels that carry keys for stronger layers. The subscription host delivers the AmneziaWG preshared key and the REALITY parameters over a classical TLS profile. SOPS and age protect the OpenTofu passphrase, the restic password and every transport credential with X25519.
- Three nginx profiles pin `X25519:prime256v1:secp384r1`: P1, the REALITY self-steal site and the subscription host. The other nginx and Python services take the OpenSSL default and are hybrid on Debian 13.
- P0 key agreement follows the REALITY target. Target selection decides whether a P0 session is hybrid.
- SSH is already hybrid, so Ansible secret delivery to nodes is hybrid.

## Ranked gaps

Ranked by exposure: how long the recorded ciphertext stays useful, and how much other material it protects. The operator accepted migrations 1 to 4 on 2026-12-03.

| Rank | Gap | Decision | Task |
|---|---|---|---|
| 1 | SOPS documents and age files use X25519 recipients. They live longest and protect every other secret. | Accepted: one hybrid `age1pq1` recipient, leak detectors and validators first, then update, rotate and re-encrypt. | SCT-1796295524389433 |
| 2 | Three nginx profiles pin classical groups. The subscription host delivers per-device credentials over them, and the self-steal site decides the P0 group of its node. | Accepted: hybrid-first group list on OpenSSL 3.5; classical list on older OpenSSL. | ANS-1796295992948470 |
| 3 | Cascade and split-hop WireGuard tunnels run without a preshared key by default and carry all client traffic of their cohort. | Accepted: required preshared key on both sides. | ANS-1796296225974174 |
| 4 | P0 follows a classical REALITY target. | Accepted: admit only borrowed targets that select X25519MLKEM768. | XRY-1796296442092933 |
| 5 | Unchecked items (see below). | Accepted as research. | SEC-1796296656683615 |

Rejected:

- VLESS Encryption over REALITY: stays on HOLD under `docs/decisions/0006-pq-reality-adoption.md`, because no supported client path expresses it. Rank 4 gives P0 hybrid key agreement without a client change.
- A preshared key for Tailnet management: the vendor protocol has no preshared key setting, and secrets cross the Tailnet only inside SSH, which is already hybrid.
- A move of SSH to `mlkem768x25519-sha256`: SSH already uses the `sntrup761x25519-sha512` hybrid, so the change removes no exposure.
- Post-quantum signatures (certificates, SSH host keys, the REALITY authentication key): a signature break allows impersonation after the break, not decryption of recorded traffic, and public certificate authorities issue no ML-DSA certificates.
- OpenTofu state and restic backups: their encryption is symmetric; rank 1 covers the passphrase and the password.

## Not checked

Task SEC-1796296656683615 covers these items.

- The sing-box and RIPDPI client key shares for P2 and P0.
- The Go version of the Naive build and the WARP vendor protocol.
- The ECH key type of Hysteria.
- The nginx and OpenSSL versions on the current nodes.

---
id: SEC-1796287450681858
title: Inventory classical key agreement and plan hybrid post-quantum migration
kind: research
status: done
area: security
priority: high
risk: standard
owner: primary
parent: null
blocked_by: []
spec_mode: not-required
openspec_change: null
created: 2026-12-03
updated: 2026-12-03
spec_reason: research-only
related_tasks: []
closed_at: "2026-12-03T12:13:36Z"
closed_reason: "All acceptance criteria are met: the per-layer inventory, the observed groups, the age and SOPS check, the ranked gaps with follow-up tasks, and the ADR 0006 review."
evidence_summary: docs/research/pq-key-agreement-inventory-2026-12.md (inventory and ranked gaps); local loopback lab and age/SOPS results in docs/tasks/work/SEC-1796287450681858.md; follow-up tasks SCT-1796295524389433, ANS-1796295992948470, ANS-1796296225974174, XRY-1796296442092933, SEC-1796296656683615; ADR 0006 review 2026-12-03; merged in PRs 883, 884, 885 and 887.
---

## Context

On 2026-12-02 the NSA told national security system owners to accelerate the move to post-quantum cryptography immediately. A joint ONCD, NSA and CISA statement on the same day says that frontier AI companies disclosed discoveries that affect some cryptography in current use, and that the current assessment is "no immediate and widespread threat". On 2026-12-03 eight large technology vendors published a joint statement that supports a fast move to the NIST post-quantum standards. The affected algorithms are not public; vendor comments point to RSA and elliptic-curve cryptography. A record-now, decrypt-later adversary therefore can have a shorter horizon than the quantum timeline assumed. A hybrid exchange (X25519 with ML-KEM-768) stays secure while one of its two parts holds, so it is the target shape.

A first source pass found this state:

- SOPS and age encrypt secrets and state backups to X25519 recipients only. This ciphertext lives longest and protects every other key.
- AmneziaWG renders a `PresharedKey` for every peer of `awg0`, which mixes a symmetric secret into the Curve25519 handshake. The `cascade-ingress` and `cascade-egress` tunnels make the preshared key optional, and its default is empty.
- VLESS Encryption (`mlkem768x25519plus`) over REALITY is on HOLD under `docs/decisions/0006-pq-reality-adoption.md`. REALITY authentication is X25519 only, and its public key is in every client configuration. The REALITY ML-DSA-65 settings are not exposed.
- nginx XHTTP pins `ssl_ecdh_curve X25519:prime256v1:secp384r1` because OpenSSL 3.0 on Ubuntu 24.04 refuses a hybrid group. OpenSSL 3.5 on Debian 13 accepts `X25519MLKEM768`, and large ordinary sites now offer it, so its absence can become a fingerprint.
- Hysteria2 runs `v2.13.0-go1.27.3`. Go `crypto/tls` enables `X25519MLKEM768` by default, but the negotiated group was not observed.
- SSH prefers `sntrup761x25519-sha512@openssh.com`; `mlkem768x25519-sha256` waits for a minimum-version qualification.
- Tailscale management transport uses WireGuard without a preshared key.

## Goal

A research record in `docs/research/` gives, for each layer, the key agreement and signature algorithms in use, the observed negotiated group, the record-now, decrypt-later exposure, and the hybrid option with its version floor and fingerprint effect. Each accepted migration has its own follow-up task.

## Acceptance criteria

- The record covers SOPS and age, AmneziaWG (`awg0` and cascade tunnels), REALITY and VLESS, nginx XHTTP, Hysteria2, SSH, Tailscale management transport, and the OpenTofu state backend encryption.
- Each row cites the source file or pinned version that sets the algorithm. A row that a staging node observed says so; a row taken only from source says so.
- The negotiated TLS group is observed for P0, P1 and P2, and the SSH key exchange is observed from the operator host. With no live staging node, the operator accepted on 2026-12-03 a local loopback lab that runs the pinned binaries with the rendered TLS and SSH settings. The record holds no address, key, share link or other secret value.
- The record states whether the pinned age and SOPS releases accept a hybrid ML-KEM recipient, and what a re-encryption of every SOPS document and state backup needs.
- The gaps are ranked by exposure. Each accepted migration has a new portfolio task, and each rejected one has a reason in the record.
- The ADR 0006 HOLD decision is reviewed against this record, and the review result is written in the ADR.

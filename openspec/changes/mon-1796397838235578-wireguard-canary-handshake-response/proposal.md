# Change: Accept the WireGuard canary only on a valid handshake response

Task ID: `MON-1796397838235578`

## Why

The daily rule-drift canary (`scripts/tspu-canary.sh`) records one verdict per probe and compares it with the previous day. Its WireGuard probe sends a type-1 header and zero bytes and reports `pass` on any UDP reply within 3 s. No WireGuard server answers that payload, so a pass can only come from an echo or an unrelated datagram, and a fail cannot tell a dropped initiation from a wrong endpoint. The verdict therefore says nothing about how the path treats a WireGuard handshake. The canary ADR already requires that a probe fails when the endpoint does not return the expected response shape.

## What Changes

- The probe builds a real handshake initiation from a dedicated canary peer key pair and the canary endpoint's public key.
- It passes only for a 92-byte type-2 response whose receiver index matches the initiation's sender index.
- Without a configured canary peer it reports `skip`.

## Capabilities

### New Capabilities

- `operations/wireguard-canary-handshake`: handshake-validated WireGuard canary verdicts.

### Modified Capabilities

- None.

## Impact

- Scripts: `scripts/tspu-canary.sh` and a small helper for the Noise IK initiation.
- Tests: `tests/unit/test_tspu_canary.py`.
- Docs: `docs/decisions/0025-operator-script-decisions.md` and the canary operator documentation.
- Operator input: a private canary peer file on the canary box. The canary endpoint must list the canary public key as a peer.

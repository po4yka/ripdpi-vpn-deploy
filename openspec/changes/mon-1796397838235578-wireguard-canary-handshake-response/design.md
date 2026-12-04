## Context

The canary runs daily from cron on a test box and compares verdicts with the previous day. A WireGuard responder answers only an initiation whose MAC1 is keyed by its public key and whose encrypted static key belongs to a configured peer.

## Goals / Non-Goals

- Goal: a `pass` means the endpoint completed the first handshake round trip for the canary peer.
- Non-goal: establishing a tunnel, sending data, or probing AmneziaWG obfuscation parameters.

## Decisions

- Build the initiation with a small Noise IK implementation: X25519 and ChaCha20-Poly1305 from the `cryptography` package, which `requirements.txt` already locks and which becomes a direct entry in `requirements.in`, and BLAKE2s from the standard library. Rejected: calling `wg` or a kernel interface, because the canary box must not need root or a configured interface.
- Read the canary private key and the endpoint public key from one private file named by an environment variable; refuse a file that is not owner-only. Rejected: passing keys in environment variables or arguments, because they reach process listings and cron mail.
- The canary peer is its own identity with its own key pair, listed on the canary endpoint like any device; it is never reused by a device.
- Accept only a 92-byte reply with type 2, three zero reserved bytes and a receiver index equal to the sender index. Any other reply is `fail` with a categorical reason; no reply in the deadline is `fail`; no configured peer is `skip`.

## Contracts and ownership

- `scripts/tspu-canary.sh`, the initiation helper, `tests/unit/test_tspu_canary.py`, `docs/decisions/0025-operator-script-decisions.md`. One writer.

## Risks / Trade-offs

- The canary endpoint must be updated to accept the canary peer -> until it is, the probe reports `fail` every day, which the day-over-day comparison shows as stable, not as a shift.
- A hand-written Noise implementation can be wrong -> tests check the initiation against a fixed vector computed by an independent implementation.

## Migration Plan

Forward only. A canary box without the new file reports `skip` for this probe. Rollback reverts the change.

# MON-1796397838235578: Accept the WireGuard canary only on a valid handshake response

## Objective

The rule-drift canary's WireGuard probe passes only when the endpoint completes the first handshake round trip for a dedicated canary peer.

## Ownership

`scripts/tspu-canary.sh`, a new initiation helper under `scripts/`, `tests/unit/test_tspu_canary.py`, `docs/decisions/0025-operator-script-decisions.md`. One writer.

## Verification

Planning: `./taskctl validate` and strict OpenSpec validation. Implementation: `python3 -m pytest tests/unit/test_tspu_canary.py`, `make shellcheck`, `make python-lint`. Staging: one canary run against a staging endpoint that lists the canary peer reports `pass`.

## Execution

- [ ] MON-1796397894859046 Build the canary handshake initiation and validate the 92-byte type-2 response with its receiver index, with stub-responder tests #bug @item:MON-1796397838235578
- [ ] MON-1796397912360182 Read the canary peer from an owner-only private file, report skip without it, and document the input in the canary ADR entry #bug @item:MON-1796397838235578
- [ ] MON-1796397930884225 Run the canary once against a staging endpoint that lists the canary peer and record the verdict #bug @item:MON-1796397838235578

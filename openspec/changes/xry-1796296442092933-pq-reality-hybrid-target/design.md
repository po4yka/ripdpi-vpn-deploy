## Context

See `proposal.md`. `scripts/reality_target_validation.py` runs DNS and TLS in a bounded worker. Its TLS handshake forces X25519 only, falls back to the default groups on failure, and reports `x25519_unavailable`. Reports contain categories and counts, never target names. The monitor (`scripts/reality-target-monitor-probe.sh`, `make monitor-reality-target`) runs it daily from a filtered vantage and notifies after two unhealthy runs.

## Goals / Non-Goals

- Goal: every new borrowed target makes P0 sessions hybrid for clients that offer the hybrid group.
- Goal: drift of an accepted target is visible within two monitor runs.
- Non-goal: VLESS Encryption; ADR 0006 HOLD is unchanged.
- Non-goal: automatic target replacement; the validator never edits secrets or deploys.
- Non-goal: the REALITY authentication key, which stays X25519 by protocol.

## Decisions

- Keep the X25519-only handshake: a target must still accept the REALITY client's X25519 share. Add a second handshake that offers X25519MLKEM768 and X25519 and records the selected group.
- The probe uses a pinned tool that reports the selected group. Python `ssl` in the pinned 3.12 has no API that returns the negotiated group, so the implementation uses the pinned OpenSSL command line through the existing bounded worker, and records its version. Rejected: a new Python dependency.
- Refuse at admission, warn in the monitor. A refusal at the monitor would remove a working target without a replacement.
- Owned self-steal (`TARGET_MODE=owned-public`) reports the group without refusal until ANS-1796295992948470 is live on the node's OS.
- Correct the code comment that says REALITY clients offer only X25519.

## Contracts and ownership

- Scripts: `scripts/reality_target_validation.py`, `scripts/reality-target-monitor-probe.sh`.
- Tests: `tests/unit/` for the parser and categories, `tests/unit/test_reality_target_validation_native.py` with a controlled hybrid and classical TLS server.
- No secrets, schema, Xray template or client change.

## Risks / Trade-offs

- Fewer admissible targets → large ordinary sites already offer the hybrid group; the native test and a target scan confirm that candidates remain.
- The OpenSSL on the operator machine differs from CI → the worker checks the tool version and returns `unavailable` when the hybrid group is unknown to it, which fails admission closed.

## Migration Plan

1. Land the observation, the admission rule and tests.
2. Run validation against the current accepted target. If it is `classical`, choose a hybrid candidate through the normal target change process.
3. Enable the monitor report.

Rollback: revert the change; admission returns to the previous checks.

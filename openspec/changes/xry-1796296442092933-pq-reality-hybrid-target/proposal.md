# Change: Admit only REALITY targets that select X25519MLKEM768

Task ID: `XRY-1796296442092933`

## Why

The local lab of SEC-1796287450681858 showed that an authenticated REALITY session selects the same TLS group as its target: X25519MLKEM768 when the target selects it, X25519 otherwise. The P0 key agreement is therefore decided by target selection, not by Xray settings. With a classical target, a recording adversary can decrypt P0 sessions later after a break of X25519.

VLESS Encryption (`mlkem768x25519plus`) stays on HOLD under `docs/decisions/0006-pq-reality-adoption.md`, because no supported client path expresses it. Target selection gives P0 hybrid key agreement without a new client field, a new secret or a change to that HOLD.

`scripts/reality_target_validation.py` today checks identity, TLS 1.3 and H2 with an X25519-only probe, and does not observe the selected group. Its comment says that REALITY clients offer only X25519; the lab showed that the `firefox` and `chrome` uTLS fingerprints also offer X25519MLKEM768.

## What Changes

- Target validation observes the group that the target selects when a client offers X25519MLKEM768 and X25519, and reports it as a category.
- Admission of a borrowed target refuses a candidate that does not select X25519MLKEM768.
- The recurring monitor reports an accepted target that stops selecting the hybrid group; it never edits secrets or deploys.
- Owned self-steal targets report the group too. They become hybrid through ANS-1796295992948470 on OpenSSL 3.5 nodes; until then their classical group is reported, not refused.
- BREAKING: an operator cannot admit a new borrowed target that selects only classical groups.

## Capabilities

### New Capabilities

- None.

### Modified Capabilities

- `transports/reality-target-validation`: adds observation of the selected key-exchange group and a hybrid admission rule for borrowed targets.

## Impact

- Scripts: `scripts/reality_target_validation.py`, `scripts/reality-target-monitor-probe.sh`, and their unit and native tests.
- Docs: `scripts/CLAUDE.md` records the new admission rule beside the existing REALITY validation note.
- Clients: none. The client fingerprint already offers the hybrid group.

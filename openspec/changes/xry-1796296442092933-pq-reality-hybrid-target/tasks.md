# XRY-1796296442092933: Admit only REALITY targets that select X25519MLKEM768

## Objective

Target validation reports the group each target selects for a hybrid-capable client, admission refuses a borrowed candidate that is not hybrid, and the monitor reports an accepted target that becomes classical.

## Ownership

`scripts/reality_target_validation.py`, `scripts/reality-target-monitor-probe.sh`, their tests and `scripts/CLAUDE.md`. Step 4 reads the active target through the secrets gate from a filtered vantage and needs operator authorization. One writer.

## Execution

- [ ] XRY-1796296502698106 Observe the selected group with a hybrid-and-classical handshake in the bounded worker, with parser and native tests for hybrid, classical and unavailable #feature @item:XRY-1796296442092933
- [ ] XRY-1796296527090248 Refuse borrowed candidates that are not hybrid while keeping the accepted target unchanged, with tests #feature @item:XRY-1796296442092933
- [ ] XRY-1796296551165946 Report a classical accepted target after two monitor runs without edits, and record the rule in the scripts folder note #feature @item:XRY-1796296442092933
- [ ] XRY-1796296577493101 Validate the current accepted target and choose a hybrid candidate if it is classical #feature @item:XRY-1796296442092933

## Verification

Planning: `./taskctl validate`, strict OpenSpec validation and `make docs-check`. Implementation: the matching unit tests, `tests/unit/test_reality_target_validation_native.py`, `make shellcheck` and `make python-lint`, then `make check`. Operator: one validation of the accepted target from a filtered vantage.

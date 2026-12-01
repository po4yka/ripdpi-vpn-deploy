## Purpose

Deliver and verify the complete Python CLI while removing authored Rust and
retaining trusted installation, test coverage and release integrity. The Rust
test transfer is complete, so the vpnd suite is guarded by complete execution
and a no-skip gate instead of a frozen Rust baseline.

## ADDED Requirements

### Requirement: REQ-PYDELIVERY-SUITE — Complete vpnd test execution

The vpnd test suite MUST run completely and MUST fail when any case fails or is
skipped. Hypothesis properties MUST keep their explicit regression seeds,
snapshots MUST keep their machine-contract assertions, and mutation checks MUST
continue. All four platform test partitions MUST run their relevant positive
and failure cases.

#### Scenario: A skipped case fails the suite

- **WHEN** a vpnd test case is skipped in setup, call or teardown during `make vpnd-test`
- **THEN** the run fails even if every other case passes

#### Scenario: Retain every platform check

- **WHEN** CI runs the vpnd test partitions
- **THEN** each platform partition runs its relevant positive and failure cases

## REMOVED Requirements

### Requirement: REQ-PYDELIVERY-TESTS — Exhaustive assertion and property transfer

**Reason**: The requirement gated Rust removal, which merged in pull request 283 at `6a606bf4` after all 206 baseline functions passed in Python. No Rust code remains. The transfer gate added only one check that no other gate makes: 205 of the 355 vpnd test functions keep their names, while the other 150 have no such check. No client, release or audit reads the baseline commit `5365cbd4`, which stays in Git history and in the archived `replace-vpnd-with-python` change.

**Migration**: REQ-PYDELIVERY-SUITE keeps the no-skip, property, snapshot, mutation and platform rules. Remove `vpnd/test-transfer.json`, `vpnd/test-inventory.md`, the `# Rust test:` annotations, `scripts/check-vpnd-test-transfer.py` and its unit test, the `vpnd-parity-check` Make target and its CI step, and the `--vpnd-results` evidence option. A deleted or renamed vpnd test is reviewed like any other test change under the "Writing tests" rules in `AGENTS.md`.

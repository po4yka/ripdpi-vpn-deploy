# Change: Retire the vpnd Rust test-transfer gate

Task ID: `VPD-1796125571763781`

## Why

The Rust `vpnd` was replaced by Python in pull request 283 (`6a606bf4`). To make that replacement safe, REQ-PYDELIVERY-TESTS required every one of the 206 baseline Rust test functions to map to a passed Python test. The machinery for it stayed after the port: `vpnd/test-inventory.md` (the frozen list of Rust functions at baseline `5365cbd4`), `vpnd/test-transfer.json` (the mapping), 206 `# Rust test:` comments in 24 test files, `scripts/check-vpnd-test-transfer.py`, the `vpnd-parity-check` Make target in `ci-fast` and CI, and rules in `AGENTS.md` and `vpnd/CLAUDE.md` that make each vpnd test rename or deletion update the mapping.

The port is finished and no Rust code remains. A read of what the gate checks today shows:

- Skipped and failing cases already fail `make vpnd-test` (`--fail-on-vpnd-skip` in `vpnd/tests/conftest.py`, and the pytest exit status). The gate adds nothing there.
- The only check that no other gate makes: one of the 205 annotated test functions (of 355 vpnd test functions) is deleted or renamed. A deletion of any of the other 150 is not checked. The selection follows Rust origin, not risk.
- No client, release or audit reads the baseline commit. It stays in Git history and in the archived `replace-vpnd-with-python` change.

The owner chose to remove the machinery and keep the no-skip gate.

## What Changes

- **BREAKING** (contributor surface only): the `vpnd-parity-check` Make target is removed from `make`, `ci-fast` and the `_python-vpnd.yml` test step.
- Remove `vpnd/test-transfer.json`, `vpnd/test-inventory.md`, all `# Rust test:` annotations, `scripts/check-vpnd-test-transfer.py` and `tests/unit/test_vpnd_test_transfer.py`.
- `vpnd/tests/conftest.py` keeps only the `--fail-on-vpnd-skip` gate; the `--vpnd-results` evidence file and its source fingerprint go away, and `make vpnd-test` no longer writes `vpnd/test-results.json`.
- `scripts/prepare-vpnd-mutation-tree.py` drops its refusal to exclude an annotated test from mutation runs.
- Remove the annotation rule from `AGENTS.md` ("Writing tests") and the baseline notes from `vpnd/CLAUDE.md`, `vpnd/README.md`, `tests/CLAUDE.md`, `scripts/DESIGN-NOTES.md` and `docs/reference/testing.md`.

## Capabilities

### New Capabilities

- None.

### Modified Capabilities

- `vpnd/python-delivery`: REQ-PYDELIVERY-TESTS is removed, and the new REQ-PYDELIVERY-SUITE "Complete vpnd test execution" keeps its rules other than the Rust mapping: the suite fails on a skipped or failed case, properties keep their regression seeds, snapshots keep their machine-contract assertions, mutation checks continue, and every platform partition runs.

## Impact

- Make and CI: `Makefile`, `.gitignore`, `.github/workflows/_python-vpnd.yml`, `tests/unit/test_make_strict_gates.py`, `tests/unit/test_vpnd_dependency_contract.py`.
- Tests: `vpnd/tests/conftest.py` and 24 vpnd test files (comment lines only).
- No vpnd runtime, Ansible, Terraform, secrets, client or contract change. No live action.

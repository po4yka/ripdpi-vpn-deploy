# VPD-1796125571763781: Retire the vpnd Rust test-transfer gate

## Objective

No part of the vpnd Rust-to-Python test-transfer gate remains (manifest, baseline inventory, `# Rust test:` annotations, checker, `vpnd-parity-check` target, CI step, agent rules), and `make vpnd-test` still fails on a skipped case.

## Ownership

`vpnd/test-transfer.json`, `vpnd/test-inventory.md`, `vpnd/tests/` (conftest and annotation comments), `scripts/check-vpnd-test-transfer.py`, `scripts/prepare-vpnd-mutation-tree.py`, `tests/unit/test_vpnd_test_transfer.py`, `tests/unit/test_make_strict_gates.py`, `tests/unit/test_vpnd_dependency_contract.py`, `Makefile`, `.gitignore`, `.github/workflows/_python-vpnd.yml`, `AGENTS.md`, `vpnd/CLAUDE.md`, `vpnd/README.md`, `tests/CLAUDE.md`, `scripts/DESIGN-NOTES.md`, `docs/reference/testing.md`. Spec `vpnd/python-delivery` by delta. Single lane.

## Execution

- [x] VPD-1796127709227867 Remove the transfer manifest, baseline inventory, annotations, checker, Make target and CI step, keeping the no-skip gate #chore !low @item:VPD-1796125571763781
- [x] VPD-1796128894044341 Update the agent rules, vpnd notes and testing reference, then run the vpnd, docs and Make and CI contract checks #chore !low @item:VPD-1796125571763781

## Verification

Local: `make vpnd-test vpnd-lint`, `make docs-check`, `python3 -m pytest tests/unit/test_agent_instructions.py tests/unit/test_ci_dependency_selection.py tests/unit/test_make_strict_gates.py tests/unit/test_vpnd_dependency_contract.py tests/unit/test_mutation_workflow.py`, a scratch run of the no-skip gate, `./taskctl validate`. Remote CI: the pull request's checks, including the vpnd test partitions. Dry-run, staging, live, client and artifact: not applicable; no runtime, deployment or release input changes.

## Context

See `proposal.md`. The transfer gate compared three sources: the Rust function list in `vpnd/test-inventory.md`, the mapping in `vpnd/test-transfer.json`, and the `# Rust test:` comments above Python test functions. It then read `vpnd/test-results.json`, which `make vpnd-test` wrote through `--vpnd-results`, and required every mapped node to pass all three phases with a matching source fingerprint.

## Goals / Non-Goals

- Goal: remove every part of the transfer gate and every rule that keeps it alive.
- Goal: keep the part that still catches a real regression: `make vpnd-test` fails when a case is skipped.
- Non-goal: a replacement check for deleted or renamed tests (for example a minimum test count). Test deletions are reviewed under the "Writing tests" rules in `AGENTS.md`, as for every other suite.
- Non-goal: remove `runner.ansible.rotate`, the builder that `vpnd/CLAUDE.md` said exists for the parity baseline. It has no command caller, but `tests/unit/test_operator_verb_scope.py` and `vpnd/tests/test_runner.py` still exercise it; its removal is a separate decision.
- Non-goal: edit archived OpenSpec changes, task records or `CHANGELOG.md` that mention the gate; they are history. The generated `scripts/` inventory of the active change `scr-1796032247444463-package-operator-scripts-safe-io` is a snapshot at a fixed commit and also stays.
- Non-goal: catch a skip raised at module level during collection. That path goes to a different pytest hook; the removed gate did not catch it either.

## Decisions

- Remove REQ-PYDELIVERY-TESTS and add REQ-PYDELIVERY-SUITE. The old requirement's scenarios are about the transfer "before Rust removal", which ended, and a MODIFIED block must keep every existing scenario. The old requirement was also the only spec text that required the no-skip gate, the property seeds, the snapshot contracts, the mutation checks and the platform partitions; the new requirement keeps those rules, so a later change cannot drop them without a spec change.
- Rewrite `vpnd/tests/conftest.py` to record only skipped node IDs. The previous code kept every phase outcome for the JSON evidence file; with that file gone, a skip list gives the same exit status (setup, call and teardown skips, and `xfail`, which pytest reports as skipped, all still fail the run).
- Delete the annotation comments with a script that removes only lines that match `^\s*# Rust test: vpnd/\S+\.rs::\w+$`. The diff has 206 deleted lines in `vpnd/tests` and no added line, so it is reviewable as is.
- Remove the `/vpnd/test-results.json` ignore rule, because no target writes that file any more. An operator checkout that ran the old target can delete its stale copy.

## Contracts and ownership

- Spec `vpnd/python-delivery` (REQ-PYDELIVERY-TESTS removed, REQ-PYDELIVERY-SUITE added).
- Make targets `vpnd-test`, `ci-fast` and the removed `vpnd-parity-check`; the `_python-vpnd.yml` test step; their contract tests.
- Agent instructions `AGENTS.md`, `vpnd/CLAUDE.md`, `tests/CLAUDE.md`.

## Risks / Trade-offs

- A deleted or renamed former Rust test is no longer caught automatically → the same is true today for the other 150 vpnd test functions; review and the "Writing tests" rule cover both.
- Skip detection moves to new code → a scratch run showed exit 0 without skips, exit 1 with a marker skip and a fixture skip under `--fail-on-vpnd-skip`, and exit 0 without the flag.

## Migration Plan

Forward: contributors stop running `make vpnd-parity-check`; CI drops the call in the same change. Rollback: revert the commit; the restored gate reads its restored manifest and inventory, and the annotations come back with the revert.

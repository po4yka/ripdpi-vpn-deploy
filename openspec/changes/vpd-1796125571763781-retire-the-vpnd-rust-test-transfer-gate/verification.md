---
task_id: VPD-1796125571763781
change: vpd-1796125571763781-retire-the-vpnd-rust-test-transfer-gate
commit_sha: null
local: required
local_evidence: "Uncommitted tree on 5f5f67bb under a host load average of 500 to 970. No local make vpnd-test run exited 0: the first run had 568 passed and 25 failed (23 test functions); those 25 cases rerun on a clean 5f5f67bb worktree gave 24 failed there and 23 failed on this branch; a second full run had 5 failed, all also in the first set. Every failure is a signal, timeout, real-HTTP, installer or terminal test, and they fail on the clean base too, so the remote CI vpnd partitions are the pass evidence. make vpnd-lint exit 0 (ruff clean, mypy no issues in 37 files); make docs-check 12 passed; pytest of test_agent_instructions, test_ci_dependency_selection, test_make_strict_gates, test_vpnd_dependency_contract and test_mutation_workflow 210 passed and 1 timing failure (test_cloud_init_schema_child_wait_uses_the_remaining_input_deadline) that passed when rerun alone; a scratch pytest run with the new conftest exited 0 without skips, 1 with a marker skip and a fixture skip under --fail-on-vpnd-skip, and 0 without the flag; the annotation diff in vpnd/tests is 206 deleted comment lines and no added line."
remote_ci: required
remote_ci_evidence: null
dry_run: not_applicable
dry_run_evidence: No Ansible, inventory or deployment input changes.
staging: not_applicable
staging_evidence: No staging host is involved; the change touches tests, Make, CI wiring and documentation only.
live: not_applicable
live_evidence: No live action and no runtime change.
client: not_applicable
client_evidence: No client artifact or contract changes.
artifact: not_applicable
artifact_evidence: No release artifact or vpnd runtime source changes.
---

# Verification

## Requirement evidence

| Requirement | Execution step | Evidence | Result |
|---|---|---|---|
| REQ-PYDELIVERY-SUITE | VPD-1796127709227867 | `make vpnd-test` keeps `--fail-on-vpnd-skip`; a scratch pytest run with the new `vpnd/tests/conftest.py` exited 1 with a marker skip and a fixture skip and 0 without skips; the `_python-vpnd.yml` test step still runs `make vpnd-test` on every platform partition (`tests/unit/test_vpnd_dependency_contract.py` passed) | passed |
| REQ-PYDELIVERY-SUITE | VPD-1796128894044341 | `vpnd/CLAUDE.md` keeps the seed and snapshot rules and states the no-skip gate; `docs/reference/testing.md` states that a skipped case fails `make vpnd-test`; `make docs-check` 12 passed | passed |
| REQ-PYDELIVERY-TESTS | VPD-1796127709227867 | requirement removed: manifest, inventory, annotations, checker, its unit test, `vpnd-parity-check` and its CI call are deleted; `make vpnd-test` keeps `--fail-on-vpnd-skip`, proven by the scratch skip run; `git grep` finds no remaining reference outside archived changes, task history, `CHANGELOG.md`, this change and the frozen `scr-1796032247444463` scripts inventory | passed |
| REQ-PYDELIVERY-TESTS | VPD-1796128894044341 | requirement removed from the notes: `AGENTS.md`, `vpnd/CLAUDE.md`, `vpnd/README.md`, `tests/CLAUDE.md`, `scripts/DESIGN-NOTES.md` and `docs/reference/testing.md` no longer name the gate; `make docs-check` 12 passed; Make, CI and agent-instruction contract tests passed | passed |

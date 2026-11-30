# CIC-1796032420749051: Remove disposable CI servers that outlived their run

## Objective

A scheduled, fail-closed sweep removes disposable CI servers whose own run
could not destroy them, and never selects any other server.

## Ownership

`scripts/ci-orphan-sweep.py`, `.github/workflows/ci-disposable-orphan-sweep.yml`,
`tests/unit/test_ci_orphan_sweep.py`,
`tests/unit/test_credentialed_deploy_gate_contract.py` and the sweep section of
`docs/how-to/ci-real-deploy.md`. One writer; `scripts/staging-cleanup-guard.py`
is reused read-only.

## Execution

- [x] CIC-1796032840667002 Add the fail-closed sweep script with a fake-API test suite (scripts/ci-orphan-sweep.py, tests/unit/test_ci_orphan_sweep.py) #feature !high @item:CIC-1796032420749051
- [x] CIC-1796033010614869 Add the scheduled sweep workflow and list it in the credentialed gate contract test #feature !high @item:CIC-1796032420749051
- [x] CIC-1796033153096297 Describe the sweep in docs/how-to/ci-real-deploy.md #feature !high @item:CIC-1796032420749051
- [ ] CIC-1796033595369089 Approve one dry-run dispatch after merge and record its report #feature !high @item:CIC-1796032420749051

## Verification

- Local: `python3 -m pytest tests/unit/test_ci_orphan_sweep.py tests/unit/test_credentialed_deploy_gate_contract.py`,
  `make actionlint-check`, `make zizmor-check`, `make docs-check`.
- Remote CI: the pull request checks.
- Dry run and live: after merge, one approved `workflow_dispatch` with
  `dry_run: true`; its JSON report is the evidence. No staging, client or
  artifact gate applies.

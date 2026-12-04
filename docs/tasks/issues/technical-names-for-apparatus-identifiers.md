---
id: SCR-1796397953358001
title: Rename identifiers that carry forbidden labels and tighten the label check
kind: chore
status: backlog
area: scripts
priority: low
risk: standard
owner: unassigned
parent: null
blocked_by: []
spec_mode: required
openspec_change: scr-1796397953358001-technical-names-for-apparatus-identifiers
created: 2026-12-04
updated: 2026-12-04
related_tasks: [SCR-1796396509542692, SCR-1796397546637127, MON-1796397838235578, TST-1796397673583954, SCR-1796397612313555]
---

## Goal

`LABEL_WORDS` in `tests/unit/test_docs_index.py` matches regulator and filtering-apparatus names only in their exact case, so that existing repository identifiers that contain those tokens still pass: the rule-drift canary (`scripts/tspu-canary.sh`, its Make target, its cron entry in `scripts/install-operator-crons.sh` and `tests/unit/test_tspu_canary.py`) and the block-checker wrapper (`scripts/run-rkn-block-checker.sh`, `scripts/rkn-block-checker-url-set.yaml`, `.github/workflows/rkn-block-checker-baseline.yml`). These names break the hard rule against such labels, and the case-sensitive exception weakens the docs check. The repository names them by technical signature, and the label check matches place, regulator and apparatus names in any case, like the carrier forms.

## Acceptance criteria

1. The canary script, Make target, cron entry and test file, and the block-checker wrapper, URL set, workflow, artifact and state directory names use technical-signature names; `git grep` finds the old identifiers only where they name the upstream third-party package pin and its CLI.
2. `scripts/install-operator-crons.sh` replaces an installed cron line that calls the old Make target, so an operator box that reinstalls its crons keeps the daily canary.
3. Every current doc reference (`docs/how-to/`, `docs/decisions/`, generated `docs/reference/make-targets.md` through `make docs-reference`) uses the new names.
4. `LABEL_WORDS` matches the place, regulator and apparatus words case-insensitively, and a parametrized case in `tests/unit/test_docs_index.py` shows that a lower-case form in a heading or table cell fails the check.
5. `make docs-check` and the touched script tests pass.

---
id: SCR-1796397476592460
title: Check nested secret keys in the secrets coverage check
kind: bug
status: backlog
area: scripts
priority: medium
risk: standard
owner: unassigned
parent: null
blocked_by: []
spec_mode: not-required
openspec_change: null
created: 2026-12-04
updated: 2026-12-04
spec_reason: tooling-only
related_tasks: []
---

## Goal

`scripts/check-secrets-coverage.py` compares only top-level identifiers (`EXPECTED_SECRET_TOPLEVEL` and the `legitimate` set in `main()`) against `secrets/prod.secrets.example.yaml`. A template that reads a nested key under a secret top-level, such as an `xray` sub-key the example lacks, passes the check and fails only at deploy time. The check resolves attribute and item chains rooted at secret top-levels and reports nested keys that the example document does not define.

## Acceptance criteria

1. The script walks `Getattr` and constant `Getitem` chains in the Jinja AST that start at a secret top-level and resolves each against the example document.
2. A chain whose key path is absent from the example is reported with the template path and the dotted key path; no secret value is printed.
3. Chains through dynamic subscripts or loop variables are handled explicitly (resolved through the loop source or listed as unresolved), not silently accepted.
4. `tests/unit/test_secrets_coverage.py` gains a case with a template reading a missing nested key and asserts that the check reports it; the case fails on the current code, which accepts the template, and passes after the fix. The current tree passes the check, or each real finding is fixed in the example file.

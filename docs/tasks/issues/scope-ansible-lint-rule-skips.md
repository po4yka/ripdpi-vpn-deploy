---
id: CIC-1796396443200676
title: Scope ansible-lint rule skips to the paths that need them
kind: chore
status: backlog
area: ci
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

`.ansible-lint` skips five rules for the whole repository. Their reasons hold only for narrow cases: `name[casing]` and `var-naming[no-role-prefix]` for Molecule verify and test plays, `command-instead-of-module` for read-only `systemctl is-active` assertions in three playbooks. `ignore-errors` is stale because no Ansible task uses `ignore_errors` any more, so the skip only hides future swallowed task errors. `role-name` covers 22 hyphenated roles whose names are public interfaces. Production role code is linted for every rule except where a recorded reason applies.

## Acceptance criteria

1. `ignore-errors` is removed from `skip_list`, and `make validate` passes.
2. `name[casing]`, `var-naming[no-role-prefix]` and `command-instead-of-module` are no longer in the global `skip_list`; they are skipped only for Molecule paths and the named playbook tasks (through `.ansible-lint-ignore` entries or per-task `# noqa`), and any production role finding is fixed.
3. The `role-name` skip stays, and a decision record under `docs/decisions/` states that hyphenated role names are public interfaces referenced by CI, docs and operator commands and are not renamed.
4. A regression check fails when a production role task uses `ignore_errors`: running ansible-lint on a fixture role with that task reports `ignore-errors`.

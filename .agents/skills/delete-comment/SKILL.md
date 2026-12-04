---
name: delete-comment
description: Remove source comments under the repository's comment ban and ratchet. Classifies each comment as tautology, stale, excuse or decision record, deletes it, moves decisions into ADRs and files excuses as tasks, then lowers the baseline. Use for "/delete-comment", "remove comments from <path>", a comment-check failure, or shrinking tests/comment-baseline.json.
---

# Delete comments

Tracked source carries no comments. `scripts/check-comments.py` enforces this with a ratchet: `tests/comment-baseline.json` grandfathers a per-file count of comment lines that may only shrink, CI fails on a new comment, and it also fails when a count drops without the baseline being lowered. This skill removes grandfathered comments without losing what they recorded.

## Scope

Take the paths the user names. Without paths, take the largest entries in `tests/comment-baseline.json` and agree the batch size with the user. More than about 150 comment lines is a fan-out job: batch by directory and give each agent this file plus its file list.

```bash
python3 scripts/check-comments.py --list <path>...
```

Each JSON line is one comment line. Consecutive whole-line comments form one block; judge blocks, after reading the code around them.

## Classify each block

| Category | Test | Action |
|---|---|---|
| Tautology | Restates what names, structure or the next line already show; section banners | Delete |
| Stale | Names code, files, flags, versions or behaviour that no longer exist or match (grep the names); commented-out code | Delete |
| Excuse | Justifies a shortcut instead of fixing it: TODO, FIXME, HACK, `shortcut:`, "for now", "workaround until", "best effort because", a swallowed error or magic number explained away | Delete and file a task |
| Decision record | A non-obvious why that a maintainer would otherwise reverse and cause a regression: security or threat-model property, wire or protocol constraint, ordering, version quirk, measured value | Delete and move into an ADR |

Three kinds are not comments for this rule and stay:

- **Directive**: text a tool reads (`noqa`, `shellcheck disable=`, `yamllint disable`, Rego `METADATA`, `ansible_managed`, the version after a digest-pinned action). If the scanner listed it, add its pattern to `DIRECTIVE` in `scripts/check-comments.py` with a case in `tests/unit/test_check_comments.py`.
- **Asserted**: a test or tool reads the exact text. Check with `git grep -nF '<fragment>' -- tests scripts .github Makefile`.
- **Reference**: in operator input files only (`secrets/*.example*`, `ansible/group_vars/`, `ansible/roles/*/defaults/main.yml`, tool config), the units, allowed values or source of a value. It stays until the value has a home in `secrets/schema.json` descriptions or a reference page; never use this for code files.

## Act

1. Delete with the file-edit tool, keeping code byte-for-byte otherwise. An inline comment loses its leading whitespace too. A block left empty gets the language's no-op (`:` in shell, `pass` in Python). Keep Jinja whitespace control: `{#-` and `-#}` trim neighbours, so check the render.
2. Decision records: before writing, check whether the nearest `CLAUDE.md`, `DESIGN-NOTES.md` or a page under `docs/` already states it; if so, cite that page instead of copying. Otherwise add the decision to the subsystem's ADR in `docs/decisions/`, or create the next numbered record from the template in `docs/STYLE.md` and list it in `docs/decisions/README.md` and `docs/README.md`. Accepted records are immutable: a new decision for an area with an accepted record goes into a new numbered record that links the earlier one. Keep every concrete fact the comment held, and point at the file and symbol, never a line number.
3. Excuses: search `./taskctl list --json` for an existing task, then file one per root cause with `$mdtask-create`, describing the shortcut, where it is (file and symbol), what it risks and the proper fix. Group excuses that share one fix.
4. Never quote secret values or add carrier, ISP, geographic or operator labels; describe secrets by field name.

## Verify

```bash
python3 scripts/check-comments.py --update
```

Then run the narrow check for each touched area from the `AGENTS.md` table: `make snapshot-update` and review the golden diff for template comments (only comment lines may change), `make molecule-test ROLE=<role>` when a role's rendered output changed, `make tf-test` / `make tf-policy-verify` for Terraform and Rego, `make shellcheck`, `make python-lint`, and the unit tests for touched scripts. Run `make docs-check` after adding ADRs. Commit the deletions, the ADRs, the lowered baseline and the task files together as `refactor(<scope>): remove comments from <area>`.

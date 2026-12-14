# Behaviour specs

Each file states what one capability must do now. Read the spec before you change the behaviour it covers. When the behaviour changes, change the spec in the same commit. There are no delta files, no change folders and no archive step; Git history keeps earlier versions. [Decision 0034](../decisions/0034-living-specs-without-openspec.md) gives the reason.

## Layout

- `docs/specs/<area>/<capability>.md` for a capability inside an area (`ansible`, `ci`, `clients`, `monitoring`, `network`, `operations`, `security`, `terraform`, `transports`, `vpnd`).
- `docs/specs/<capability>.md` for a capability that has no area.
- File names are lower-case kebab-case. Add a new capability file when no existing file covers the behaviour.

## Format

```markdown
# <capability> Specification

Covers: `scripts/example.py`, `ansible/roles/example/*`

## Purpose
One or two sentences: what the capability protects or delivers.

## Requirements
### Requirement: REQ-<AREA>-<NAME> — <short title>

<Normative text with MUST, MUST NOT or SHOULD.>

#### Scenario: <short title>

- **WHEN** <condition>
- **THEN** <observable result>
```

- The `Covers:` line names the code that implements the capability as backticked globs, separated by a comma and a space. `*` also matches `/`, so `ansible/roles/example/*` covers the whole role. Every glob must match a tracked file outside `docs/`; `tests/unit/test_spec_drift.py` enforces this. When a pull request changes a covered file but none of its specs, `scripts/check-spec-drift.py` prints a warning in the pre-commit hook and in the CI selection job. The warning never fails a check: a refactor that keeps behaviour needs no spec change.
- A requirement states intent, invariants and non-goals that the code cannot show.
- A scenario is an acceptance criterion that a test or a command can check. When a test proves the scenario, name it under the scenario, for example `Test: tests/unit/test_example.py::test_refuses_foreign_owner`.
- Keep requirement IDs stable. A rename changes every reference, so search for the old ID first.
- Remove a requirement in the commit that removes its behaviour.

## Planned behaviour

Do not write planned behaviour into a spec. Planned work is in [the backlog](../backlog.md). The pull request that implements a backlog item writes its spec change.

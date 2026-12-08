---
id: SCR-1796742361351004
title: Retire generated tasking skills in favour of taskctl enforcement
kind: chore
status: done
area: scripts
priority: low
risk: standard
owner: Repository maintainer
parent: null
blocked_by: []
spec_mode: required
openspec_change: scr-1796742361351004-retire-tasking-skills
created: 2026-12-08
updated: 2026-12-08
related_tasks: []
closed_at: "2026-12-08T18:15:56Z"
closed_reason: The generated tasking skills, their aliases and the generated-asset lock are retired; taskctl enforces the tracked-work lifecycle.
evidence_summary: "Implementation aed3b169 (PR #931); local tests and taskctl verify passed; main ci run 48114714859 passed on 4fbb48ae; change archived as 2026-12-08-scr-1796742361351004-retire-tasking-skills."
---

## Goal

The repository ships no generated tasking skill, skill alias or generated-asset lock. `./taskctl` enforces the tracked-work lifecycle without them, and no `taskctl` refusal changes. OpenSpec change: `scr-1796742361351004-retire-tasking-skills`.

## Acceptance criteria

- `./taskctl validate` passes with no tasking skill, alias or lock present.
- The `taskctl` tests still show the committed-review, archive and board refusals.
- No test, fixture or evaluation case reads a deleted skill, and a test refuses a skill directory with a retired name.
- `operator-skill-workflows` no longer contains `REQ-SKILL-HANDOFF` and contains `REQ-SKILL-TASKCTL-ENFORCEMENT` after archive.
- `make check` passes, or each failing target is a known local environment failure.

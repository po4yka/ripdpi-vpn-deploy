---
id: SCR-1796790558627101
title: Retire the vpn-deploy, vpn-bootstrap, security-review and ansible-role skills
kind: chore
status: done
area: scripts
priority: low
risk: standard
owner: unassigned
parent: null
blocked_by: []
spec_mode: required
openspec_change: scr-1796790558627101-retire-ops-skills
created: 2026-12-09
updated: 2026-12-09
related_tasks: []
closed_at: "2026-12-09T06:26:17Z"
closed_reason: The vpn-deploy, vpn-bootstrap, security-review and ansible-role skills are retired; vpn-acceptance and vpn-cleanup stay, and deployment and bootstrap follow the deploy runbook.
evidence_summary: "Implementation 8dffde6c (PR #939); local tests, docs-check, task-check and the guard mutation check passed; main ci run 48235515479 passed in attempt 2; change archived."
---

## Goal

The repository ships only the `vpn-acceptance` and `vpn-cleanup` skills. Deployment, bootstrap, role implementation and security review follow the runbooks in `docs/` and the decision boundaries in `AGENTS.md`. OpenSpec change: `scr-1796790558627101-retire-ops-skills`.

## Acceptance criteria

- No skill or `.claude/skills` alias named `vpn-deploy`, `vpn-bootstrap`, `security-review` or `ansible-role` is tracked, and a test refuses one.
- All eight evaluation cases remain; the five for retired skills have an empty skill list, and the fixture check accepts them.
- `AGENTS.md` names only the two retained skills and links the deploy runbook.
- `operator-skill-workflows` states the modified `REQ-SKILL-LIFECYCLE` and `REQ-SKILL-EVALUATION` after archive.
- `make task-check` and `make docs-check` pass.

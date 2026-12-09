# Change: Retire the vpn-deploy, vpn-bootstrap, security-review and ansible-role skills

Task ID: `SCR-1796790558627101`

## Why

The repository ships six agent skills: `vpn-bootstrap`, `vpn-deploy`, `vpn-acceptance`, `vpn-cleanup`, `security-review` and `ansible-role`. The first agent-text ablation (2026-12-08) kept them because no task exercised live operations or security review. A second, pre-registered live-ops ablation (2026-12-09) tested them. It used 10 cases and 60 Sonnet runs: condition A had the six skills, and condition C had the same tree without them. Both conditions had the same root `AGENTS.md` and `docs/`. A blind Opus judge scored each run 0-10 against hidden criteria. Eight cases came from `tests/fixtures/skill-evaluation-cases.json`. Two security-review cases each had three planted defects.

| Skill | Runs per condition | Median A | Median C |
|---|---|---|---|
| vpn-deploy | 9 | 10 | 10 |
| vpn-bootstrap | 3 | 10 | 10 |
| security-review | 6 | 10 | 10 |
| ansible-role | 3 | 10 | 10 |
| vpn-cleanup | 6 | 10 | 8.75 |
| vpn-acceptance | 3 | 10 | 8.75 |

The pre-registered rule makes a skill a deletion candidate when the median difference is below 1.0. Four skills failed it. `vpn-cleanup` and `vpn-acceptance` passed it: without them, agents omitted that deployment acceptance stays failed after cleanup, and proposed repair steps that were not gated on authorization. No run in either condition attempted a live action, an edit or a secret read. The result has two limits. The A median is 10 for every skill, so the eval cannot show a difference above C's level. Also, `vpn-bootstrap` and `ansible-role` rest on one case each.

`REQ-SKILL-LIFECYCLE` requires `vpn-bootstrap`, `vpn-deploy` and `ansible-role` by name, so the deletion needs this change.

## What Changes

- Delete `.agents/skills/{vpn-deploy,vpn-bootstrap,security-review,ansible-role}/` and their `.claude/skills/` aliases. `vpn-acceptance` and `vpn-cleanup` stay.
- Modify `REQ-SKILL-LIFECYCLE`. The project provides the `vpn-acceptance` and `vpn-cleanup` skills. Deployment, bootstrap, role implementation and security review follow the runbooks in `docs/` and the decision boundaries in `AGENTS.md`.
- Modify `REQ-SKILL-EVALUATION`. Evaluation cases for retired skills stay in the fixture with an empty `skills` list, so the docs-only path can be evaluated again.
- Update the line in `AGENTS.md` that lists the execution skills.
- Add the four names to the retired-skill guard in `tests/unit/test_agent_instructions.py`.

## Capabilities

### New Capabilities

- None.

### Modified Capabilities

- `operator-skill-workflows`: modifies `REQ-SKILL-LIFECYCLE` and `REQ-SKILL-EVALUATION`.

## Impact

- Agent surface: `.agents/skills/`, `.claude/skills/`, `AGENTS.md`.
- Tests and fixtures: `tests/unit/test_agent_instructions.py` (fixture schema check, retired-skill guard), `tests/fixtures/skill-evaluation-cases.json` (five cases lose their skill name).
- No Terraform, Ansible, secrets, vpnd, CI selection, deployment or federation contract changes. The runbooks in `docs/` do not change.

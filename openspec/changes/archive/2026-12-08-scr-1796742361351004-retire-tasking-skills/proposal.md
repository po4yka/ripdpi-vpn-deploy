# Change: Retire the generated tasking skills

Task ID: `SCR-1796742361351004`

## Why

The repository ships eleven agent skills for tracked work: `mdtask`, `mdtask-create`, `mdtask-next`, `openspec-apply-change`, `openspec-archive-change`, `openspec-explore`, `openspec-propose`, `openspec-sync-specs`, `openspec-update-change`, `sdd` and `repo-task-board`. A blinded ablation of agent-facing text (2026-12-08) found that agent outcomes did not change when this text was removed: all 18 runs passed every probe and judge criterion with or without it. The pre-registered prune rule deletes a text set whose removal costs less than 2 median points, and this set failed that rule. In 69 real sessions, `openspec-explore`, `openspec-sync-specs` and `openspec-update-change` were never opened.

The skills were kept in the first prune because `taskctl` validates them against `tools/tasking/generated-assets.lock.json`, and because `REQ-SKILL-HANDOFF` in `operator-skill-workflows` names OpenSpec skills. This change removes that coupling. `taskctl` already enforces the lifecycle rules that the skills describe: transitions, the committed-review snapshot before close, archive through `./taskctl openspec archive`, stable ID allocation and board freshness. The policy stays readable in `docs/tasks/README.md`.

## What Changes

- Remove the eleven tasking skills from `.agents/skills/`, together with their `.claude/skills/` and `.github/skills/` aliases and `.agents/skills/.openspec-target`.
- Remove `tools/tasking/generated-assets.lock.json` and the `taskctl validate` check that compares skill files with it. `taskctl validate` no longer fails when the skill files are absent.
- `taskctl` keeps every lifecycle refusal that it has now. No portfolio, mdtask, OpenSpec or federation behavior changes.
- Remove `REQ-SKILL-HANDOFF` from `operator-skill-workflows`. Add `REQ-SKILL-TASKCTL-ENFORCEMENT`, which states that the tracked-work lifecycle is enforced by `taskctl` and not by skill text.
- Add one line to `AGENTS.md` that points to `./taskctl` and `docs/tasks/README.md`.

## Capabilities

### New Capabilities

- None.

### Modified Capabilities

- `operator-skill-workflows`: removes `REQ-SKILL-HANDOFF` and adds `REQ-SKILL-TASKCTL-ENFORCEMENT`.

## Impact

- Scripts: `scripts/tasks/taskctl.py` (removes the generated-asset constants and check), `scripts/tests/test_taskctl.py`.
- Agent surface: `.agents/skills/`, `.claude/skills/`, `.github/skills/`, `AGENTS.md`, `.pre-commit-config.yaml` (removes the exclusion for the generated skills), `scripts/select-ci-checks.py` (removes the `.github/skills/` selector if the directory goes away).
- Tests and fixtures: `tests/unit/test_task_contract_workflow.py` (the archive-order test reads skill text), `tests/fixtures/skill-evaluation-cases.json` (one case names two OpenSpec skills).
- Contracts: the federation contract (`tools/tasking/federation-contract-v1.json`) does not name the skills and does not change. The client repository's tasking setup is not affected.
- No Terraform, Ansible, secrets, vpnd or deployment surface changes.

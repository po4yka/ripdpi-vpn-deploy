## Context

`scripts/tasks/taskctl.py` defines `GENERATED_SKILL_NAMES` (ten skills), `ALIAS_SKILL_NAMES` (those ten plus `repo-task-board`), `GENERATED_ASSET_PATHS` and `COMPATIBILITY_SKILL_ROOTS`. `validate_generated_assets()` runs inside `validate_repository()` and fails when a locked skill file is missing or has drifted, or when a `.claude/skills` or `.github/skills` alias is missing. Because of this check, no skill can be deleted without a change to `taskctl`. See `proposal.md` for the evidence that the skill text does not change agent outcomes.

`taskctl` already enforces the rules that the skills describe: `close prepare` refuses without a committed review snapshot (`committed_review_policy_enforced`), archive runs only through `./taskctl openspec archive`, `steps add` allocates IDs, and `validate` refuses a stale board.

## Goals / Non-Goals

- Goal: remove the eleven tasking skills, their aliases and the generated-asset lock, and keep every lifecycle refusal in `taskctl`.
- Goal: `./taskctl validate` passes with no tasking skill present.
- Non-goal: change the portfolio schema, mdtask or OpenSpec pins, the federation contract or `docs/tasks/README.md` policy.
- Non-goal: remove the other skills (`ansible-role`, `vpn-*`, `security-review`). `REQ-SKILL-LIFECYCLE` still requires them, and they need a separate live-ops evaluation.

## Decisions

- **Delete the generated-asset check instead of emptying the lock.** An empty lock would keep the version pins and alias logic for no files. Rejected alternative: keep the lock with an empty `files` map.
- **Keep the mdtask and OpenSpec version pins in `tools/tasking/project.json` and `make task-tools`.** `taskctl` still runs both tools. Only the lock's own copy of the pins goes away.
- **Pin the archive order through behavior, not skill text.** `tests/unit/test_task_contract_workflow.py::test_archive_workflow_commits_review_before_archive_and_close` reads `openspec-archive-change/SKILL.md`. Delete it. The implementation step names the existing `taskctl` test that already shows `close prepare` refusing an uncommitted review snapshot. If no such test exists, the step adds one to `scripts/tests/test_taskctl.py`.
- **Remove the `exploration-to-authorized-implementation` evaluation case.** It names two deleted skills. The authorization boundary it tests is covered by the `AGENTS.md` decision boundaries. `REQ-SKILL-EVALUATION` still holds through the remaining cases.
- **One pointer line in `AGENTS.md`**: "Tracked work goes through `./taskctl`; `docs/tasks/README.md` is the policy." Rejected alternative: restore the deleted "Tasks and specifications" section. The ablation gave it no measurable value.

## Contracts and ownership

- `scripts/tasks/taskctl.py`, `scripts/tests/test_taskctl.py`: remove the constants and `validate_generated_assets`. Update the fixtures that build skill files or aliases.
- `.agents/skills/{mdtask,mdtask-create,mdtask-next,openspec-*,sdd,repo-task-board}`, `.agents/skills/.openspec-target`, `.claude/skills/<same names>`, `.github/skills/`: delete.
- `tools/tasking/generated-assets.lock.json`, and its entry in `tools/tasking/THIRD_PARTY_NOTICES.md` if there is one: delete.
- `.pre-commit-config.yaml`: remove the `\.agents/skills/(mdtask.*|sdd|repo-task-board|openspec-.*)/.*` exclusion.
- `scripts/select-ci-checks.py`: remove the `.github/skills/` row when that directory no longer exists, and update its test.
- `tests/unit/test_task_contract_workflow.py`, `tests/fixtures/skill-evaluation-cases.json`, `AGENTS.md`.
- No Terraform root, Ansible role, vpnd surface, secret or configuration contract changes.

## Risks / Trade-offs

- An agent that previously read a skill now learns the workflow from `./taskctl --help`, error messages and `docs/tasks/README.md`. Mitigation: `taskctl` fails closed, and every refusal names the correct command.
- Upstream `openspec` or `mdtask` updates can try to regenerate skills into `.agents/skills/`. Mitigation: `.openspec-target` is removed, and the implementation step adds a case to `tests/unit/test_agent_instructions.py` that fails when `.agents/skills/` holds a skill with a retired name.
- The client repository can have copied the skills. The federation contract does not name them, so the client's validation is not affected.

## Migration Plan

One pull request removes the files and the check together, so no commit has a lock that names missing files. Rollback is `git revert` of that commit. There is no runtime, staging or live rollout, and no external effect.

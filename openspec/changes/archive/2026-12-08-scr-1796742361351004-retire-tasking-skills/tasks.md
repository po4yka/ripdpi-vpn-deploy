# SCR-1796742361351004: Retire the generated tasking skills

## Objective

The repository ships no generated tasking skill, alias or generated-asset lock. `./taskctl validate` passes without them, and every lifecycle refusal of `taskctl` is unchanged.

## Ownership

`scripts/tasks/taskctl.py`, `scripts/tests/test_taskctl.py`, `.agents/skills/` (the eleven tasking skills and `.openspec-target`), `.claude/skills/` and `.github/skills/` aliases, `tools/tasking/generated-assets.lock.json`, `.pre-commit-config.yaml`, `scripts/select-ci-checks.py` and its test, `tests/unit/test_task_contract_workflow.py`, `tests/unit/test_agent_instructions.py`, `tests/fixtures/skill-evaluation-cases.json`, `AGENTS.md`. One writer; one commit removes the files and the check together.

## Execution

- [x] SCR-1796742635010644 Remove the generated-asset constants and validate_generated_assets from taskctl and update its tests so validate passes with no tasking skill present #chore !low @item:SCR-1796742361351004
- [x] SCR-1796742718280576 Delete the eleven tasking skills, their .claude and .github aliases, .openspec-target and the generated-asset lock, and remove the pre-commit exclusion and the .github/skills CI selector #chore !low @item:SCR-1796742361351004
- [x] SCR-1796742782532684 Replace the archive-order skill-text test with a taskctl behavior test, remove the evaluation case that names deleted skills, and add a retired-skill-name guard #chore !low @item:SCR-1796742361351004
- [x] SCR-1796742850421474 Add the taskctl pointer line to AGENTS.md and run the local gates listed under Verification #chore !low @item:SCR-1796742361351004

## Verification

- Local: `python3 -m pytest scripts/tests/test_taskctl.py tests/unit/test_task_contract_workflow.py tests/unit/test_agent_instructions.py tests/unit/test_ci_dependency_selection.py`, `./taskctl validate`, `./taskctl openspec cli validate scr-1796742361351004-retire-tasking-skills --strict`, `make task-check`, `make check` (the change touches shared scripts and CI selection).
- Remote CI: the pull request's required checks.
- Dry-run, staging, live, client and artifact gates do not apply: the change edits repository tooling and agent text only.

# SCR-1796790558627101: Retire the vpn-deploy, vpn-bootstrap, security-review and ansible-role skills

## Objective

The repository ships only the `vpn-acceptance` and `vpn-cleanup` skills. Every evaluation case stays in the fixture, a test refuses the four retired names, and `AGENTS.md` routes deployment and bootstrap to the deploy runbook.

## Ownership

`.agents/skills/{vpn-deploy,vpn-bootstrap,security-review,ansible-role}/`, `.claude/skills/{same names}`, `tests/unit/test_agent_instructions.py`, `tests/fixtures/skill-evaluation-cases.json`, `AGENTS.md`. One writer; one commit removes the skills and updates the tests and the fixture together.

## Execution

- [ ] SCR-1796790727972862 Delete the vpn-deploy, vpn-bootstrap, security-review and ansible-role skills and their .claude aliases #chore !low @item:SCR-1796790558627101
- [ ] SCR-1796790817301488 Relax the evaluation-case check, clear the skill names of the five retired-skill cases and extend the retired-skill guard #chore !low @item:SCR-1796790558627101
- [ ] SCR-1796790904250579 Replace the execution-skill line in AGENTS.md and run the local gates listed under Verification #chore !low @item:SCR-1796790558627101

## Verification

- Local: `python3 -m pytest tests/unit/test_agent_instructions.py tests/unit/test_docs_index.py`, `./taskctl validate`, `./taskctl openspec cli validate scr-1796790558627101-retire-ops-skills --strict`, `make task-check`, `make docs-check`.
- Remote CI: the pull request's required checks.
- Dry-run, staging, live, client and artifact gates do not apply: the change edits agent text and its tests only.

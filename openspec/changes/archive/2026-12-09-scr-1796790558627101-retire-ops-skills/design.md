## Context

`.agents/skills/` holds six skills, each with a `.claude/skills/<name>` alias. `tests/unit/test_agent_instructions.py` checks the skill frontmatter and aliases. It also checks that every evaluation case names at least one available skill, and that no retired tasking skill comes back. `REQ-SKILL-LIFECYCLE` requires five of the skills by name. `proposal.md` gives the ablation evidence. Its protocol, cases, planted-defect patches and scores are kept out of the tree, in the operator's local artifacts.

The four skills link only to pages that stay: `docs/how-to/deploy.md`, `docs/how-to/ci-real-deploy.md`, `docs/how-to/tailnet-management.md`, `docs/how-to/change-recipes.md`, `docs/how-to/operator-maintenance.md`, `docs/tutorials/quickstart.md` and `docs/reference/*`. No other file links to the skills, except the execution-skill line in `AGENTS.md`.

## Goals / Non-Goals

- Goal: delete `vpn-deploy`, `vpn-bootstrap`, `security-review` and `ansible-role` with their aliases, and keep `vpn-acceptance` and `vpn-cleanup`.
- Goal: keep every evaluation case, so the docs-only path can be evaluated again.
- Non-goal: move skill text into `docs/`. The ablation gave that text no measurable value over the current runbooks.
- Non-goal: add the two security-review cases to the fixture. They need planted-defect patches, and the fixture schema holds text only.
- Non-goal: change any runbook, Make target, role, vpnd command or CI selector.

## Decisions

- **Keep the retired-skill cases with `"skills": []`.** The schema check changes from "names at least one available skill" to "names only available skills". Rejected alternative: delete the five cases. They are the only retained criteria for authorized deployment, failed dry-run, the empty limit and staging bootstrap, which `REQ-SKILL-EVALUATION` names.
- **Restate `REQ-SKILL-LIFECYCLE` instead of removing it.** The requirement keeps its ID and covers the two skills that stay. Deployment, bootstrap, role implementation and security review are routed to `docs/` and `AGENTS.md`. Rejected alternative: remove the requirement and add a new one. That would break the trace from earlier verification records.
- **One guard for all retired skill names.** Rename `test_retired_tasking_skills_stay_out_of_the_tree` to `test_retired_skills_stay_out_of_the_tree` and add the four names to its set. Rejected alternative: a second test with the same logic.
- **`AGENTS.md` line:** "Skills live in `.agents/skills/<name>/SKILL.md`: `vpn-acceptance` (evidence) and `vpn-cleanup` (temporary-resource retirement). Deployment and bootstrap follow [the deploy runbook](docs/how-to/deploy.md); preparing a PR does not authorize a live recipe."

## Contracts and ownership

- `.agents/skills/{vpn-deploy,vpn-bootstrap,security-review,ansible-role}/`, `.claude/skills/{same names}`: delete.
- `tests/unit/test_agent_instructions.py`: relax the evaluation-case check, and rename and extend the retired-skill guard.
- `tests/fixtures/skill-evaluation-cases.json`: set `"skills": []` on the five cases that name a deleted skill.
- `AGENTS.md`: replace the execution-skill line.
- `openspec/specs/operator-skill-workflows/spec.md`: changes only through this change's archive.

## Risks / Trade-offs

- **Ceiling effect.** Condition A scored 10 on every skill, so a benefit above C's level cannot be measured. A rare failure that 3 runs per case did not sample can be lost. Mitigation: the cases stay in the fixture, and `git revert` restores a skill.
- **Security-review checklist.** The skill held a threat-model checklist that no single page repeats. Without it, 2 of 3 runs on one case missed part of one planted defect, and all of them still blocked the merge. The pre-registered rule does not count that as a loss. A later eval can reopen the question with the same patches.
- **Tool regeneration.** No tool generates these skills, so no lock or regeneration path applies.

## Migration Plan

One pull request deletes the skills and updates `AGENTS.md`, the fixture and the tests together. Rollback is `git revert` of that commit. There is no runtime, staging or live rollout.

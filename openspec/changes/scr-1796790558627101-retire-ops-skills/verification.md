---
task_id: SCR-1796790558627101
change: scr-1796790558627101-retire-ops-skills
commit_sha: 8dffde6ce875b6fc57e2bd4cae700747b72d1621
local: passed
local_evidence: "At this commit (the rebase merge of 89c053bd with the same patch-id): pytest tests/unit/test_agent_instructions.py tests/unit/test_docs_index.py exit 0 (18 passed). Before the merge, on 89c053bd: make docs-check exit 0, make task-check exit 0, ./taskctl openspec cli validate --strict valid, and test_retired_skills_stay_out_of_the_tree failed as expected when .agents/skills/vpn-deploy/SKILL.md was added back."
remote_ci: passed
remote_ci_evidence: "ci run 48235515479 (https://github.com/po4yka/ripdpi-vpn-deploy/actions/runs/48235515479) passed on main 8dffde6c in attempt 2. Attempt 1 failed only in tofu test (hetzner), where setup-opentofu could not fetch the OpenTofu release index (connect ETIMEDOUT), and in the required-checks aggregate; the rerun of the failed jobs passed."
dry_run: not_applicable
dry_run_evidence: Agent text and its tests only; no deployment plan applies.
staging: not_applicable
staging_evidence: No staging host is involved.
live: not_applicable
live_evidence: No provider, credential, repository setting or runtime mutation is included.
client: not_applicable
client_evidence: No emitted client document, bundle or federation contract changes.
artifact: not_applicable
artifact_evidence: No release or generated deployment artifact changes.
---

# Verification

## Requirement evidence

| Requirement | Execution step | Evidence | Result |
|---|---|---|---|
| REQ-SKILL-LIFECYCLE | SCR-1796790727972862 | `git ls-files .agents/skills .claude/skills` lists only `vpn-acceptance` and `vpn-cleanup` | passed |
| REQ-SKILL-LIFECYCLE | SCR-1796790817301488 | `test_retired_skills_stay_out_of_the_tree` passes and lists the four names; it failed with the path when `.agents/skills/vpn-deploy/SKILL.md` was added back | passed |
| REQ-SKILL-EVALUATION | SCR-1796790817301488 | `tests/fixtures/skill-evaluation-cases.json` holds 8 cases, 5 with `"skills": []`; `test_skill_evaluation_cases_are_usable_and_reference_available_skills` passes | passed |
| REQ-SKILL-LIFECYCLE | SCR-1796790904250579 | `AGENTS.md` names only `vpn-acceptance` and `vpn-cleanup` and links `docs/how-to/deploy.md`; `make task-check` and `make docs-check` exit 0 | passed |

---
task_id: SCR-1796742361351004
change: scr-1796742361351004-retire-tasking-skills
commit_sha: aed3b169b5dcb4c8e24d3ebdde0248adbf24b560
local: passed
local_evidence: "At this commit (the rebase merge of b113f5f1 with the same patch-id; the narrow tests were rerun after the rebase onto main 2626ef67): pytest scripts/tests/test_taskctl.py tests/unit/test_agent_instructions.py tests/unit/test_task_contract_workflow.py tests/unit/test_ci_dependency_selection.py exit 0 (275 passed); make -k -j 4 check exit 2 only on local environment targets (vpnd-package-check setuptools pin, liveness-profile-check without sing-box, test-unit without pytest-xdist, one known vpnd-test failure); task-check, validate, ansible-lint and docs checks passed."
remote_ci: passed
remote_ci_evidence: "ci run 48114714859 (https://github.com/po4yka/ripdpi-vpn-deploy/actions/runs/48114714859) passed on main 4fbb48ae2c22656954574f05ab6a9bb36fe239af, which contains the implementation commit aed3b169; the pytest and molecule checks of pull request #931 were cancelled when it merged, so this main run is the remote evidence."
dry_run: not_applicable
dry_run_evidence: Repository tooling and agent text only; no deployment plan applies.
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
| REQ-SKILL-TASKCTL-ENFORCEMENT | SCR-1796742635010644 | `test_validation_needs_no_tasking_skill_or_lock` in `scripts/tests/test_taskctl.py`; `./taskctl validate` on this tree | passed |
| REQ-SKILL-TASKCTL-ENFORCEMENT | SCR-1796742718280576 | `git ls-files .agents/skills .claude/skills .github/skills tools/tasking` lists no tasking skill, alias, `.openspec-target` or lock | passed |
| REQ-SKILL-TASKCTL-ENFORCEMENT | SCR-1796742782532684 | `test_done_close_requires_committed_review_snapshot` passes; `test_retired_tasking_skills_stay_out_of_the_tree` passes, and fails when `.agents/skills/sdd/SKILL.md` is added back | passed |
| REQ-SKILL-HANDOFF | SCR-1796742782532684 | the archive-order skill-text test and the `exploration-to-authorized-implementation` case are removed; the four touched test files pass | passed |
| REQ-SKILL-TASKCTL-ENFORCEMENT | SCR-1796742850421474 | `make -k -j 4 check`: task-check and validate passed; the four failed targets are local environment failures named under local evidence | passed |

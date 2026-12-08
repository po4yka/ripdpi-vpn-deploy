---
task_id: SCR-1796742361351004
change: scr-1796742361351004-retire-tasking-skills
commit_sha: null
local: required
local_evidence: null
remote_ci: required
remote_ci_evidence: null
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
| REQ-SKILL-TASKCTL-ENFORCEMENT | SCR-1796742635010644 | pending: `python3 -m pytest scripts/tests/test_taskctl.py` and `./taskctl validate` with no tasking skill present | pending |
| REQ-SKILL-TASKCTL-ENFORCEMENT | SCR-1796742718280576 | pending: no tasking skill, alias or lock is tracked (`git ls-files .agents/skills .claude/skills .github/skills tools/tasking`) | pending |
| REQ-SKILL-TASKCTL-ENFORCEMENT | SCR-1796742782532684 | pending: the `taskctl` test that shows `close prepare` refusing an uncommitted review snapshot, and the retired-skill-name guard in `tests/unit/test_agent_instructions.py` | pending |
| REQ-SKILL-HANDOFF | SCR-1796742782532684 | pending: no test or evaluation case reads a deleted skill | pending |
| REQ-SKILL-TASKCTL-ENFORCEMENT | SCR-1796742850421474 | pending: `make task-check` and `make check` | pending |

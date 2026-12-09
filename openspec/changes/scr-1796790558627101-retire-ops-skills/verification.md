---
task_id: SCR-1796790558627101
change: scr-1796790558627101-retire-ops-skills
commit_sha: null
local: required
local_evidence: null
remote_ci: required
remote_ci_evidence: null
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
| REQ-SKILL-LIFECYCLE | SCR-1796790727972862 | pending: only `vpn-acceptance` and `vpn-cleanup` are tracked (`git ls-files .agents/skills .claude/skills`) | pending |
| REQ-SKILL-LIFECYCLE | SCR-1796790817301488 | pending: the retired-skill guard in `tests/unit/test_agent_instructions.py` fails for each of the four names | pending |
| REQ-SKILL-EVALUATION | SCR-1796790817301488 | pending: all eight fixture cases remain, five with an empty skill list, and the fixture check passes | pending |
| REQ-SKILL-LIFECYCLE | SCR-1796790904250579 | pending: `AGENTS.md` names only the two retained skills and links the deploy runbook; `make task-check` and `make docs-check` pass | pending |

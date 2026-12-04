---
task_id: ANS-1796396521355533
change: ans-1796396521355533-tls-identity-declared-operator-listeners
commit_sha: null
local: required
local_evidence: null
remote_ci: required
remote_ci_evidence: null
dry_run: not_applicable
dry_run_evidence: The preflight reads variables only; its unit tests evaluate it without a deploy controller run.
staging: not_applicable
staging_evidence: The guard applies to production addresses only and contacts no service.
live: not_applicable
live_evidence: Source-only guard change; the next authorized deploy runs it.
client: not_applicable
client_evidence: No client change.
artifact: not_applicable
artifact_evidence: No release artifact is produced.
---

# Verification

Planning only; implementation evidence remains required.

## Requirement evidence

| Requirement | Execution step | Evidence | Result |
|---|---|---|---|
| REQ-TLS-LISTENER-DECLARED | ANS-1796397403712595 | Preflight test with a third declared listener refuses; existing Hysteria and nginx-xhttp cases keep their verdicts | required |
| REQ-TLS-LISTENER-COVERAGE | ANS-1796397416378899 | Coverage test fails for an undeclared serving role | required |

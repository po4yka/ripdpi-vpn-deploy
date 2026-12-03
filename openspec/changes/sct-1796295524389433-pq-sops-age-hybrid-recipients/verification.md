---
task_id: SCT-1796295524389433
change: sct-1796295524389433-pq-sops-age-hybrid-recipients
commit_sha: null
local: required
local_evidence: null
remote_ci: required
remote_ci_evidence: null
dry_run: required
dry_run_evidence: null
staging: not_applicable
staging_evidence: Secrets at rest have no staging node; the dry run with the new CI identity covers decryption in the deploy path.
live: required
live_evidence: null
client: not_applicable
client_evidence: Client material is generated from the same documents; no client contract changes.
artifact: required
artifact_evidence: null
---

# Verification

Planning only; implementation evidence remains required.

## Requirement evidence

| Requirement | Execution step | Evidence | Result |
|---|---|---|---|
| REQ-PQ-AGE-LEAK-DETECT | SCT-1796295725895304 | Tests: each detector reports a lab hybrid secret key | required |
| REQ-PQ-AGE-RECIPIENT-ACCEPT | SCT-1796295751082517 | Tests: each validator accepts a lab hybrid recipient and refuses a malformed one | required |
| REQ-PQ-AGE-NO-MIX | SCT-1796295777807533 | Test: a mixed rule and a mixed document fail | required |
| REQ-PQ-AGE-KIT-HYBRID | SCT-1796295802906794 | Restore test of the stored hybrid identity; recipient published in the kit and the ops repository | required |
| REQ-PQ-AGE-KIT-HYBRID | SCT-1796295829991776 | Kit audit: zero X25519 recipients and stanzas; credentialed dry run passes with the new CI identity | required |
| REQ-PQ-AGE-KIT-HYBRID | SCT-1796295856125098 | Rotation receipts for the secrets in pre-move copies | required |

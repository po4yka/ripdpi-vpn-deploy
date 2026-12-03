---
task_id: SCT-1796295524389433
change: sct-1796295524389433-pq-sops-age-hybrid-recipients
commit_sha: null
local: required
local_evidence: null
remote_ci: required
remote_ci_evidence: null
dry_run: required
dry_run_evidence: The ops pr-preview dry run of the base after the hybrid move and merge-execute run 47145976022 (operation dry-run) both decrypted the hybrid-only documents with the hybrid CI identity and passed.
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

Steps 1 to 3 are implemented and tested locally. Steps 4 and 5 ran on 2026-12-03 with operator authorization; the deviations below stay open. Step 6 remains required.

## Requirement evidence

| Requirement | Execution step | Evidence | Result |
|---|---|---|---|
| REQ-PQ-AGE-LEAK-DETECT | SCT-1796295725895304 | `tests/unit/test_gitleaks_rules.py` (real gitleaks on a committed `age-keygen -pq` key), the user-data Rego test (`make tf-policy-verify`), `tests/unit/test_operator_automation.py` (kit snapshot scanner), `vpnd/tests/test_doctor_bundle.py` | passed |
| REQ-PQ-AGE-RECIPIENT-ACCEPT | SCT-1796295751082517 | Whole and truncated or non-Bech32 hybrid recipients in `test_operator_automation.py`, `test_ci_real_deploy.py`, `test_observability_private_pki.py`, `test_prepare_observability_staging.py`, `test_validate_ops_request.py`, `test_observability_kuma_recovery.py`, `test_observability_kuma.py` (host age encryption check) and `test_secrets_schema.py`; 622 tests passed | passed |
| REQ-PQ-AGE-NO-MIX | SCT-1796295777807533 | `tests/unit/test_validate_ops_repo.py` (mixed rule and mixed document refused, hybrid-only passes) and `tests/unit/test_hardware_age_migration.py` (classical hardware recipient not added to a hybrid document) | passed |
| REQ-PQ-AGE-KIT-HYBRID | SCT-1796295802906794 | Hybrid identity made with `age-keygen -pq` (age 1.3.2), stored in the password manager, restored from it byte-identical to the kit copy, with the same public recipient and a passing decryption test; recipient published in the kit and in the ops `config/.sops.yaml` | passed |
| REQ-PQ-AGE-KIT-HYBRID | SCT-1796295829991776 | Kit: 115 SOPS documents rotated (new data key, hybrid recipient only) and 2152 age files re-encrypted, each checked by plaintext hash, decryption with the new identity and refusal of the old one; operator re-encrypted 240 state backups and 229 recovery files and rotated 3 recovery SOPS documents. Ops: rule and three deployment documents hybrid-only, workflows read `SOPS_AGE_KEY_PQ`; dry runs passed (see front matter); classical `SOPS_AGE_KEY` deleted from all three environments. Open deviations: 11 Kuma backup archives use the separate Kuma recovery identity and stay classical; the Kuma host profile recipients change only at the next monitoring-host deploy; dated historical configuration copies still name the classical recipient; the off-site kit seal is not refreshed because the kit audit refuses pre-existing non-0600 files | passed with deviations |
| REQ-PQ-AGE-KIT-HYBRID | SCT-1796295856125098 | Rotation receipts for the secrets in pre-move copies | required |

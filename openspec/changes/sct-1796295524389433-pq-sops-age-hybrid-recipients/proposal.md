# Change: Move SOPS and age recipients to hybrid ML-KEM-768 with X25519

Task ID: `SCT-1796295524389433`

## Why

Every SOPS document and every age file of the operator kit is encrypted to one X25519 recipient. This ciphertext lives longest and protects every other secret: transport credentials, the OpenTofu state passphrase and the restic password. A record-now, decrypt-later adversary that holds a copy can decrypt all of it after a break of X25519. The 2026-12-02 NSA advice and the related vendor statements shorten the horizon that this repository can assume.

The inventory of SEC-1796287450681858 (`docs/research/pq-key-agreement-inventory-2026-12.md` and its execution record) showed that the pinned SOPS 3.13.3 and age 1.3.2 already encrypt to and decrypt from hybrid `age1pq1` recipients. It also showed that four secret-key leak detectors miss the hybrid secret key format and that eight recipient validators reject the hybrid recipient. SOPS accepts a mix of classical and hybrid recipients, and the classical identity then still decrypts the document.

## What Changes

- The leak detectors detect `AGE-SECRET-KEY-PQ-1` keys before any hybrid key exists.
- The recipient validators accept `age1pq1` recipients and keep refusing malformed ones.
- A new guard refuses a recipient list that mixes hybrid and classical age recipients.
- The operator kit moves to one hybrid identity: SOPS documents are updated and rotated, new receipts and state backups use the hybrid recipient, and old age files are re-encrypted or retired.
- BREAKING: after the move, a classical age identity no longer decrypts any kit document. CI and every operator machine need the hybrid identity.

## Capabilities

### New Capabilities

- `security/pq-secrets-at-rest`: hybrid age recipients for SOPS documents and age files, leak detection of hybrid secret keys, and refusal of mixed recipient lists.

### Modified Capabilities

- None.

## Impact

- Secrets: `.gitleaks.toml`, the SOPS documents of the local operator kit and of the ops repository, its `.sops.yaml`, and `config/age-recipient.txt` in the kit.
- Terraform policy: `terraform/policy/no_secrets_in_user_data.rego`.
- Scripts: `scripts/operator-kit.py`, `scripts/ci-real-deploy.py`, `scripts/fleet-maintenance.py`, `scripts/prepare-observability-pki.py`, `scripts/validate-ops-request.py`, `scripts/prepare-observability-staging.py`.
- Ansible: `ansible/roles/observability_kuma/` recovery contract and tasks.
- vpnd: `vpnd/src/vpnd/commands/doctor.py`.
- CI: the age identity in repository secrets.

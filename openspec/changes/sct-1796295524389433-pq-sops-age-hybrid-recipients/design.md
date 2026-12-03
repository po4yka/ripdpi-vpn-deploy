## Context

See `proposal.md`. Measured facts are in the "age and SOPS hybrid recipients" section of `docs/tasks/work/SEC-1796287450681858.md`: a hybrid recipient has 1959 characters and a hybrid secret key 77; SOPS uses the ordinary `--age` option for both kinds; a small document grows about five times; the age command refuses mixed recipients, but SOPS does not.

## Goals / Non-Goals

- Goal: every secret at rest that the repository controls is encrypted to one hybrid recipient.
- Goal: the checks that protect the classical key format protect the hybrid format before a hybrid key exists.
- Non-goal: post-quantum signatures, or the OpenTofu `pbkdf2` and `aes_gcm` layer, which is symmetric.
- Non-goal: a hardware-backed identity. The current identity is a file restored from the password manager, and the hybrid identity is stored the same way.

## Decisions

- Detectors and validators change first, in their own commit, so that no hybrid key can exist while a detector misses it.
- One hybrid identity replaces the classical identity. A mixed list is rejected because the classical identity would still decrypt every document.
- `sops updatekeys` followed by `sops rotate` for each document. `updatekeys` alone keeps the old data key, which a recorded copy already wraps with X25519.
- Copies made before the move (ops repository history, remote buckets, CI recovery bundles) are not rewritten. The secrets inside them are rotated instead, through the existing `rotate-*` targets, because only rotation removes the exposure of a recorded copy.
- Rejected: keep the classical recipient as a fallback. It keeps the full classical exposure.

## Contracts and ownership

- Detectors: `.gitleaks.toml`, `terraform/policy/no_secrets_in_user_data.rego`, `scripts/operator-kit.py`, `vpnd/src/vpnd/commands/doctor.py`.
- Validators: the recipient patterns in `scripts/operator-kit.py`, `scripts/ci-real-deploy.py`, `scripts/fleet-maintenance.py`, `scripts/prepare-observability-pki.py`, `scripts/validate-ops-request.py`, `scripts/prepare-observability-staging.py`, `ansible/roles/observability_kuma/files/observability-kuma-recovery-contract.py` and `ansible/roles/observability_kuma/tasks/main.yml`, and the Kuma backup recipient and identity patterns in `secrets/schema.json`.
- Mixed-recipient refusal: `scripts/validate-ops-repo.py` for the ops repository `.sops.yaml` rules and SOPS document metadata, and `scripts/setup_yubikey_age.py` for the recipient lists it writes.
- Secrets boundary: the operator kit `config/age-recipient.txt`, the ops repository `.sops.yaml`, and the CI age identity secret.

## Risks / Trade-offs

- A lost hybrid identity makes every document unreadable → store it in the password manager and verify a restore before the first `updatekeys`.
- Larger documents (about five times for small files) → acceptable; check that no size limit in CI or in Ansible lookups is hit.
- A tool in the chain that is not SOPS or age (for example a CI action) may not parse a hybrid recipient → the CI identity is changed and tested in a dry run before the kit moves.
- The Kuma backup runs the host's `/usr/bin/age`, and age before 1.3.0 cannot encrypt to a hybrid recipient; the backup discards age's error output. The role therefore encrypts a test message with the host's age before it accepts a hybrid backup recipient. The backup encrypts to that one recipient only; the operator recipients in the recovery contract are compared, never given to age, so the contract does not need one recipient kind.
- The gitleaks default `age-secret-key` rule filters on the keyword `age-secret-key-1`, which skips a hybrid key before the regex runs. The repository rule sets its own keyword.
- Validators check the length and the Bech32 character set of a hybrid recipient; the classical branch keeps its existing pattern. age checks the checksum where the recipient is used: `ci-real-deploy.py` encrypts a test message, and `operator-kit.py` compares the recipient with `age-keygen -y` of its identity.
- `scripts/setup_yubikey_age.py` adds a classical hardware recipient to existing documents. It refuses to add one to a hybrid document, so step 5 cannot be undone by a later hardware enrollment. A post-quantum hardware recipient is not in this change.

## Migration Plan

1. Merge the detector and validator changes with tests that use lab-only keys.
2. Make the hybrid identity, store it, test a restore, and publish its recipient in the kit and in the ops repository `.sops.yaml`.
3. Update and rotate every SOPS document; make new receipts and state backups; re-encrypt or retire old age files.
4. Replace the CI identity; run the credentialed dry run.
5. Rotate the secrets that older classical copies contain.

Rollback before step 3: remove the hybrid recipient. After step 3, rollback re-encrypts to a new classical identity with the same commands; the classical exposure then returns.

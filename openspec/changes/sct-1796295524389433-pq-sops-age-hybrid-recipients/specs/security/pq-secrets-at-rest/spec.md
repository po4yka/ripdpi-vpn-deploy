## Purpose

Keep secrets at rest safe from a record-now, decrypt-later adversary by encrypting every SOPS document and age file to a hybrid ML-KEM-768 with X25519 recipient, and by detecting hybrid secret keys wherever a classical key is detected today.

## ADDED Requirements

### Requirement: REQ-PQ-AGE-LEAK-DETECT — Hybrid secret keys are detected

Every repository check that detects an `AGE-SECRET-KEY-1` secret key MUST also detect an `AGE-SECRET-KEY-PQ-1` secret key.

#### Scenario: hybrid key in a scanned file

- **WHEN** a file that gitleaks, the user-data policy, the operator kit scanner or `vpnd doctor` scans contains a lab-generated `AGE-SECRET-KEY-PQ-1` key
- **THEN** the check reports the key as a secret

### Requirement: REQ-PQ-AGE-RECIPIENT-ACCEPT — Hybrid recipients are accepted

Every repository validator of an age recipient MUST accept a well-formed `age1pq1` recipient and MUST refuse a malformed one.

#### Scenario: hybrid recipient

- **WHEN** a validator receives a lab-generated `age1pq1` recipient
- **THEN** it accepts the recipient

#### Scenario: truncated hybrid recipient

- **WHEN** a validator receives an `age1pq1` recipient with a wrong length or a character outside the Bech32 set
- **THEN** it refuses the recipient, and age refuses a wrong checksum before the recipient is used

### Requirement: REQ-PQ-AGE-NO-MIX — No mixed recipient lists

A check MUST refuse a SOPS creation rule or a SOPS document whose age recipients mix hybrid and classical recipients.

#### Scenario: classical recipient beside a hybrid one

- **WHEN** a `.sops.yaml` rule or document metadata lists an `age1pq1` recipient and an X25519 recipient
- **THEN** the check fails and names the rule or document

### Requirement: REQ-PQ-AGE-KIT-HYBRID — The operator kit is hybrid

After the migration, every SOPS document and every age file of the operator kit MUST carry only a hybrid recipient stanza, and every SOPS data key MUST be new.

#### Scenario: kit audit

- **WHEN** the operator kit audit counts recipient fields and age header stanza types without decryption
- **THEN** it reports zero X25519 recipients and zero X25519 stanzas

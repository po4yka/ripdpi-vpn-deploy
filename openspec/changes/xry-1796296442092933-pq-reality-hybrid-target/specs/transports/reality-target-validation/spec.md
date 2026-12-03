## Purpose

Make REALITY target validation observe the TLS group that a target selects, so that P0 sessions, which mirror their target's group, use hybrid post-quantum key agreement.

## ADDED Requirements

### Requirement: REQ-PROTO-RTV-PQ-GROUP — Observe the selected key-exchange group

Target validation MUST offer X25519MLKEM768 and X25519 in one TLS 1.3 handshake to each validated name and MUST report the selected group as `hybrid`, `classical` or `unavailable`. A failed or timed-out observation MUST be `unavailable`, never `hybrid`.

#### Scenario: hybrid target

- **WHEN** a controlled TLS target selects X25519MLKEM768
- **THEN** the report shows `hybrid` for that name and contains no target name

#### Scenario: classical target

- **WHEN** a controlled TLS target supports only X25519
- **THEN** the report shows `classical` for that name

### Requirement: REQ-PROTO-RTV-PQ-ADMIT — Borrowed targets must be hybrid

Admission of a borrowed target MUST refuse a candidate for which any validated name is not `hybrid`. The refusal MUST leave the accepted target and its TLS authority unchanged.

#### Scenario: classical candidate

- **WHEN** an operator validates a borrowed candidate whose target selects X25519
- **THEN** validation fails with the category `classical_group` and the accepted target is unchanged

### Requirement: REQ-PROTO-RTV-PQ-MONITOR — Monitor reports a lost hybrid group

The recurring monitor MUST report an accepted borrowed target that is `classical` on two consecutive runs, and MUST NOT edit secrets or start a deployment.

#### Scenario: target drops the hybrid group

- **WHEN** the accepted target selects X25519 on two consecutive monitor runs
- **THEN** the monitor notifies with `classical_group` and changes nothing else

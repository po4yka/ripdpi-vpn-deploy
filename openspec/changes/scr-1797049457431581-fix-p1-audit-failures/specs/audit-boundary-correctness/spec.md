## ADDED Requirements

### Requirement: REQ-AUDIT-GRANTS — Bound and recoverable delivery

The publisher and operator MUST bind each delivery to its device and validity interval. Device operations MUST retain a safe way to finish or compensate after interruption.

#### Scenario: Multiple grants and expiry

- **WHEN** a device has grants with different lifetimes or a recipient opens an expired share
- **THEN** refresh preserves each lifetime, the registry retains the selected grant, and expired files are unavailable.

#### Scenario: Capacity or expiry during a transaction

- **WHEN** a publisher is full or a prepared grant expires
- **THEN** verification cannot make the snapshot unreadable and recovery can retire incomplete issuance without restoring revoked access.

### Requirement: REQ-AUDIT-PATH — Verify the effective data path

Operator gates MUST check each requested socket family, redirect destination, active smoke path and deployed revision.

#### Scenario: Redirect and family admission

- **WHEN** a range redirects to one socket
- **THEN** matching NAT and address family evidence suffices and an incompatible bind fails.

#### Scenario: XHTTP and source checks

- **WHEN** a web-only profile is active or inherited tags filter tasks
- **THEN** the authenticated smoke request and source comparison still run.

### Requirement: REQ-AUDIT-EVIDENCE — Preserve observations and replica ownership

The operator MUST preserve endpoint failures, expected targets and TCP stall series, and MUST refuse an unidentified nonempty replica.

#### Scenario: Cross-layer evidence

- **WHEN** one vantage resets, two targets share a collector, or TCP stalls occur
- **THEN** success cannot hide the reset, targets stay distinct and all stall metrics reach evaluation.

#### Scenario: Missing replica identity

- **WHEN** an existing destination has content without a matching repository config
- **THEN** the backup stops before synchronization.

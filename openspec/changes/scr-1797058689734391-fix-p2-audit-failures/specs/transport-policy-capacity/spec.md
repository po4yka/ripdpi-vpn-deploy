## ADDED Requirements

### Requirement: REQ-POLICY-PROFILES — Consistent protocol decisions

The controller MUST apply the effective Hysteria profile, the declared AWG family policy, all node address claims and the active REALITY listeners.

#### Scenario: Cohort defaults

- **WHEN** an operator omits the Hysteria resource profile
- **THEN** exports and liveness agree with the server and unsupported client formats fail.

#### Scenario: AWG admission

- **WHEN** a policy permits IPv6 refusal and IPv4 succeeds
- **THEN** rotation accepts the validated refusal, rejects network errors and allocation excludes all node claims.

#### Scenario: Retired cohort

- **WHEN** revocation leaves an empty REALITY cohort
- **THEN** smoke checks exercise only the remaining active listeners.

### Requirement: REQ-POLICY-ROUTES — Combined routing policy

The publisher MUST validate literal direct names and addresses together with the referenced data.

#### Scenario: Literal conflict

- **WHEN** a literal direct rule matches a forbidden destination
- **THEN** the publisher retains the previous generation.

### Requirement: REQ-POLICY-CAPACITY — Reusable capacity

The controller MUST bound completed history and retain pending recovery. The normalizer MUST release active slots without reusing quarantined endpoints.

#### Scenario: Journal growth

- **WHEN** the next operation exceeds the historical record limit
- **THEN** completed records can be compacted and unsafe writes fail before publication.

#### Scenario: UDP churn

- **WHEN** short associations close faster than the quarantine period
- **THEN** free ports remain usable and late packets do not reach a new association.

## Purpose

Make the split-hop pair a production option for family cohorts, so that the client-facing address never sources recipient traffic.

## ADDED Requirements

### Requirement: REQ-SHP-GATE — Recorded promotion gate

The system MUST record staging acceptance of family egress, fail-closed teardown and the transportless Node B deploy, plus a soak of at least 72 hours on one pair, before decision 0003 names split-hop a production option.

#### Scenario: complete gate

- **WHEN** every blocking task has staging evidence and the soak shows no recipient flow sourced from Node A
- **THEN** decision 0003 records the promotion with links to that evidence

#### Scenario: flow data unavailable

- **WHEN** no upstream flow vantage is available for the soak
- **THEN** the verification file records an operator waiver with its reason, and the decision names the waiver

### Requirement: REQ-SHP-PAIR — No half pair

The deploy path MUST refuse a Node A that enables family egress without a paired Node B in the same cohort.

#### Scenario: Node B missing

- **WHEN** a Node A enables `split_hop_family_egress` and the cohort has no split-hop egress host
- **THEN** `site.yml` fails before any change on the host

#### Scenario: complete pair

- **WHEN** the cohort has both hosts with matching tunnel inputs
- **THEN** the deploy proceeds

### Requirement: REQ-SHP-DOCS — Production documentation

The tiering table, the pilot guide, the deploy runbook and the placement rule MUST describe the pair as a TACTICAL production option with its cost, its failure mode and the egress rotation procedure.

#### Scenario: operator reads the runbook

- **WHEN** an operator plans a new family cohort
- **THEN** the runbook states when to choose a pair and links the egress rotation procedure

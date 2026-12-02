## Purpose

Show the operator what an internet-wide scanner records for a node, and fail on exposure that no node needs.

## ADDED Requirements

### Requirement: REQ-NSA-SCOPE — One node, no third party

The check MUST scan one exact node from the operator host and MUST NOT contact a third-party index, lookup or scanning service.

#### Scenario: exact node

- **WHEN** the operator runs the target for one inventory host
- **THEN** only that host's addresses are scanned

### Requirement: REQ-NSA-CONTRACT — Ports match the listener contract

The check MUST fail on any open port that is not in the node's listener contract.

#### Scenario: unexpected port

- **WHEN** a port outside the contract answers
- **THEN** the check fails and names the port class

### Requirement: REQ-NSA-SIGNALS — Scanner signals

The check MUST fail on a foreign certificate name, an open HTTP or SOCKS proxy, a public SSH banner on a family node and a default web page, and MUST report a borrowed REALITY target as a separate class without failing.

#### Scenario: borrowed REALITY target

- **WHEN** the REALITY listener presents the borrowed target's certificate
- **THEN** the report lists a borrowed-target finding and the check does not fail on it

#### Scenario: open proxy

- **WHEN** a listener relays a plain proxy request
- **THEN** the check fails

### Requirement: REQ-NSA-REPORT — Private report

The report MUST hold categories and counts only, MUST be written outside the repository with mode `0600`, and MUST NOT carry an address in its file name.

#### Scenario: report written

- **WHEN** a run completes
- **THEN** the report file is private and holds no address or certificate name

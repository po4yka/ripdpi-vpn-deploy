## Purpose

Detect a blocked split-hop egress address and replace it while the client-facing address and issued bundles stay unchanged.

## ADDED Requirements

### Requirement: REQ-SHR-DETECT — Egress block detection

The system MUST run the node-initiated direction probe on a split-hop Node B and MUST label its result as the egress of that pair.

#### Scenario: egress blocked

- **WHEN** the Node B probe fails toward domestic targets and client-direction probes to Node A pass
- **THEN** the hint names an egress block of the pair and not a client-facing block

#### Scenario: egress reachable

- **WHEN** the Node B probe passes
- **THEN** no egress block is reported

### Requirement: REQ-SHR-REPLACE — Replacement without client reissue

The operator path MUST replace the Node B egress address with no change on Node A and no client bundle re-emit.

#### Scenario: replacement completes

- **WHEN** the operator replaces the Node B egress address
- **THEN** the tunnel reconnects, an authenticated client with its unchanged bundle passes traffic, and a recipient echo shows the new address

### Requirement: REQ-SHR-FAILCLOSED — No fallback during replacement

Recipient traffic MUST NOT leave from Node A while Node B is replaced.

#### Scenario: tunnel down during replacement

- **WHEN** the tunnel is down
- **THEN** recipient flows from Node A fail instead of using Node A's uplink

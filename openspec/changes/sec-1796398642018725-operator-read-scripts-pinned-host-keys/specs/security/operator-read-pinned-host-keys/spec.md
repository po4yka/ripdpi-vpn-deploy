## Purpose

Make post-deploy operator read scripts connect only to a node whose host key the operator already pinned.

## ADDED Requirements

### Requirement: REQ-SEC-READ-PINNED-HOST-KEY — Strict host key checking for operator read scripts

`scripts/probing-summary.sh`, `scripts/sub-reads.sh` and `scripts/field-analytics-block.sh` MUST connect with strict host key checking against the pinned known_hosts file that `scripts/issue-bootstrap.sh` uses, MUST ignore the operator's SSH configuration and global known_hosts, and MUST NOT add or update a host key.

#### Scenario: pinned node

- **WHEN** the pin file holds the node's host key
- **THEN** the script connects and completes its read as before

#### Scenario: missing or mismatched pin

- **WHEN** the pin file has no entry for the node or holds a different key
- **THEN** the script exits non-zero with a categorical message that names the pin file and no address, and writes no report

## Purpose

Send traffic to domestic destinations directly from the device, so that the node egress address does not source ordinary domestic requests.

## ADDED Requirements

### Requirement: REQ-DDR-ROUTE — Domestic destinations go direct

The emitted sing-box payload MUST route destinations that match the operator-pinned domestic dataset to `direct` and MUST resolve their names through a direct resolver, before the `select` fallback.

#### Scenario: domestic destination

- **WHEN** a profile is emitted with the rule on
- **THEN** the payload holds the domestic rule after the per-app rules and before `final: select`, and a direct DNS server for the domestic domains

#### Scenario: other destination

- **WHEN** a destination matches no domestic rule
- **THEN** the payload routes it to `select`

### Requirement: REQ-DDR-PIN — Pinned dataset

The emitter MUST refuse a domestic dataset reference without a version and a digest, and the repository MUST NOT name a country, carrier or network.

#### Scenario: unpinned dataset

- **WHEN** the operator configuration names a dataset without a digest
- **THEN** the emitter refuses before any output

### Requirement: REQ-DDR-OPTOUT — Default on, per-device opt-out

The rule MUST be on by default and a per-device option MUST turn it off.

#### Scenario: device opts out

- **WHEN** a device is emitted with the opt-out
- **THEN** the payload holds no domestic rule and no direct DNS server

### Requirement: REQ-DDR-DOCS — Contract and limits

The bundle reference MUST describe the payload rules and MUST state that routing does not hide the VPN from an application that inspects interfaces or binds to the tunnel.

#### Scenario: consumer reads the contract

- **WHEN** the RIPDPI client team reads the bundle reference
- **THEN** it finds the rule order, the opt-out and the stated limit

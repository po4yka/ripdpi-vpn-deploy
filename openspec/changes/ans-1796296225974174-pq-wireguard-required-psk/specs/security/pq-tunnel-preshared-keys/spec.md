## Purpose

Keep node-to-node WireGuard tunnel traffic confidential after a break of X25519 by requiring a symmetric preshared key on every cascade and split-hop tunnel.

## ADDED Requirements

### Requirement: REQ-PQ-PSK-REQUIRED — Preshared key is required

Secrets validation MUST refuse a `cascade_secrets`, `split_hop_ingress_secrets` or `split_hop_egress_secrets` object whose `preshared_key` is missing, empty, or not a base64 encoding of 32 bytes.

#### Scenario: empty preshared key

- **WHEN** a secrets file sets `cascade_secrets.preshared_key` to an empty string
- **THEN** schema validation fails and names the field

### Requirement: REQ-PQ-PSK-RENDERED — Preshared key is always rendered

The cascade and split-hop templates MUST render a `PresharedKey` line for the tunnel peer in every configuration.

#### Scenario: rendered tunnel

- **WHEN** a role renders its tunnel configuration with valid secrets
- **THEN** the peer section contains `PresharedKey` with the configured value

### Requirement: REQ-PQ-PSK-MATCH — Both sides carry the same key

A check MUST refuse a deployment in which the ingress and egress sides of one tunnel carry different preshared keys.

#### Scenario: mismatched keys

- **WHEN** the split-hop ingress and egress secrets hold different preshared keys
- **THEN** the check fails before any node changes

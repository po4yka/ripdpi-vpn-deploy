## Purpose

Make the WireGuard canary verdict reflect a completed handshake round trip instead of any UDP reply.

## ADDED Requirements

### Requirement: REQ-WG-CANARY-RESPONSE — Handshake-validated pass

The WireGuard canary MUST send a valid handshake initiation for a dedicated canary peer and MUST report `pass` only for a 92-byte reply of message type 2 whose receiver index equals the initiation's sender index.

#### Scenario: valid response

- **WHEN** the endpoint answers the initiation with a 92-byte type-2 message carrying the matching receiver index
- **THEN** the probe reports `pass`

#### Scenario: unrelated reply

- **WHEN** the endpoint path returns a datagram of another length, type or receiver index
- **THEN** the probe reports `fail` with a categorical reason

#### Scenario: silence

- **WHEN** no reply arrives within the deadline
- **THEN** the probe reports `fail`

### Requirement: REQ-WG-CANARY-PEER — Private canary peer input

The canary MUST read its peer key pair and the endpoint public key from an owner-only private file, MUST report `skip` when no file is configured, and MUST NOT print or store key values.

#### Scenario: no peer configured

- **WHEN** the canary runs without a canary peer file
- **THEN** the WireGuard probe reports `skip`

#### Scenario: unsafe peer file

- **WHEN** the configured file is readable by other users
- **THEN** the probe refuses with a categorical reason and prints no key material

## Purpose

Make the production two-identity guard count every listener that presents the operator certificate.

## ADDED Requirements

### Requirement: REQ-TLS-LISTENER-DECLARED — Declared operator-certificate listeners

Every role that presents the operator certificate on a public listener MUST declare that listener, and the TLS identity preflight MUST build its operator listener list from the declarations of the enabled roles.

#### Scenario: third listener counted

- **WHEN** a production host uses a borrowed REALITY target and an enabled role other than Hysteria or nginx-xhttp declares an operator-certificate listener
- **THEN** the preflight refuses and names that listener unless `tls_identity_exception` holds a reason

#### Scenario: no declared listener enabled

- **WHEN** no enabled role declares an operator-certificate listener and `reality_target_network` is not `different_asn`
- **THEN** the preflight passes

### Requirement: REQ-TLS-LISTENER-COVERAGE — Undeclared serving role fails the tests

The repository tests MUST fail when a role renders the operator certificate without a listener declaration.

#### Scenario: undeclared role

- **WHEN** a role template references the operator certificate directory and the role declares no operator-certificate listener
- **THEN** the coverage test fails and names the role

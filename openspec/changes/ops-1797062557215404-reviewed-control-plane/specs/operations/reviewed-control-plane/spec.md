## Purpose

Keep the reviewed target, credential generation and operation result consistent across interruptions.

## ADDED Requirements

### Requirement: REQ-CTRL-REVIEW — Apply approved inputs

The controller MUST bind each approval to the reviewed inputs and keep infrastructure and runtime reviews separate.

#### Scenario: Input changes after review

- **WHEN** the selected plan or device inventory changes between commands
- **THEN** the controller stops before applying the changed operation.

### Requirement: REQ-CTRL-DEVICE — Preserve completion and revoke access

The controller MUST keep completion immutable, bound retained operation state and distinguish a refresh from a replacement credential.

#### Scenario: A fresh check fails

- **WHEN** a probe fails after an issue completed
- **THEN** the failure is reported and the operator can still plan revocation.

### Requirement: REQ-CTRL-DELIVERY — Publish one generation

The operator MUST receive a consistent handoff and recovery MUST select an exact snapshot.

#### Scenario: Recipient generation fails

- **WHEN** a QR write fails during a handoff
- **THEN** the previous recipient generation remains intact.

### Requirement: REQ-CTRL-INTERFACE — Share the operation contract

The operator interface MUST use the same reviewed actions and state as automation.

#### Scenario: Resume from the CLI

- **WHEN** the operator resumes a prepared device operation
- **THEN** the controller validates its identity and continues the saved action.

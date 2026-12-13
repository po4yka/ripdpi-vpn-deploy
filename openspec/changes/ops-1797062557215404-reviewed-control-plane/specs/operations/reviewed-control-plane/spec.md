## Purpose

Keep the reviewed target, credential generation and operation result consistent across interruptions.

## ADDED Requirements

### Requirement: REQ-CTRL-REVIEW — Apply approved inputs

The controller MUST bind each approval to the reviewed inputs and keep infrastructure and runtime reviews separate.

#### Scenario: Input changes after review

- **WHEN** the selected plan or device inventory changes between commands
- **THEN** the controller stops before applying the changed operation.

#### Scenario: A local fleet default selects a different node

- **WHEN** a command selects a registered node and local defaults select another inventory or alias
- **THEN** the controller uses the selected inventory and alias and checks the provider, environment and registered address before remote work.

#### Scenario: Reuse a saved plan across targets or plan kinds

- **WHEN** the runner receives an encrypted plan and its approved digest
- **THEN** it verifies the digest over the plan kind, provider, environment and plan bytes before backend initialization. It refuses old plans without this context.

### Requirement: REQ-CTRL-DEVICE — Preserve completion and revoke access

The controller MUST keep completion immutable, bound retained operation state and distinguish a refresh from a replacement credential.

#### Scenario: A fresh check fails

- **WHEN** a probe fails after an issue completed
- **THEN** the failure is reported and the operator can still plan revocation.

#### Scenario: Publication stops before the receipt

- **WHEN** a private output write or publication stops before completion
- **THEN** a retry reconciles only the recorded file. Revocation preserves unrelated files and reports unknown cleanup as a null artifact count.

### Requirement: REQ-CTRL-DELIVERY — Publish one generation

The operator MUST receive a consistent handoff and recovery MUST select an exact snapshot.

#### Scenario: Recipient generation fails

- **WHEN** a QR write fails during a handoff
- **THEN** the previous recipient generation remains intact.

#### Scenario: A cached grant differs from the current authority

- **WHEN** an operator prepares a recipient page
- **THEN** the command reads the current encrypted authority under the writer locks and checks the grant through activation. It preserves the operator's existing plaintext file.

### Requirement: REQ-CTRL-INTERFACE — Share the operation contract

The operator interface MUST use the same reviewed actions and state as automation.

#### Scenario: Resume from the CLI

- **WHEN** the operator resumes a prepared device operation
- **THEN** the controller validates its identity and continues the saved action.

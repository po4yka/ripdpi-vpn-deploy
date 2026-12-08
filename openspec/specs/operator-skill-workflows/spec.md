# operator-skill-workflows Specification

## Purpose
Provide discoverable project skills that guide the actual node lifecycle and role implementation without adding execution authority or duplicating runtime enforcement.

## Requirements

### Requirement: REQ-SKILL-LIFECYCLE — Route distinct operator work

The project MUST provide vpn-bootstrap, vpn-deploy, vpn-acceptance, vpn-cleanup and ansible-role skills with discriminating triggers, canonical command references, completion criteria and conditional supporting references.

#### Scenario: Existing-node deployment

- **WHEN** an operator requests an authorized update of named existing nodes
- **THEN** vpn-deploy checks exact inventory scope, uses dry-run before deploy and retains existing authorization within its bounds, without reenrolling the nodes.

#### Scenario: Initial staging bootstrap

- **WHEN** an operator requests one authorized disposable staging node
- **THEN** vpn-bootstrap establishes the guarded cleanup manifest before guest writes and finishes documented recovery, Tailnet and ownership prerequisites before handing off to deployment.

### Requirement: REQ-SKILL-OUTCOMES — Preserve acceptance and cleanup boundaries

The operator skills MUST distinguish source, CI, provider, host, protocol/client and human evidence, and MUST route interrupted cleanup according to its bound or unbound phase without broadening deletion authority.

#### Scenario: Required protocol fails

- **WHEN** a required authenticated protocol check fails or is unverified
- **THEN** acceptance reports that claim as incomplete and completes authorized cleanup without issuing a success claim.

### Requirement: REQ-SKILL-EVALUATION — Exercise decision boundaries

The project MUST retain realistic evaluation requests and expected observable boundaries for skill selection, authorization, failed dry-run, interrupted cleanup and incomplete live evidence.

#### Scenario: Independent evaluation

- **WHEN** the skills are evaluated without the expected answer being provided to the evaluating agent
- **THEN** the observed proposed actions can be compared with the retained criteria without executing live operations or treating the evaluation as live proof.

### Requirement: REQ-SKILL-TASKCTL-ENFORCEMENT — Enforce tracked work through taskctl

The tracked-work lifecycle MUST be enforced by `./taskctl` commands and `./taskctl validate`, and MUST NOT depend on agent skill files. The repository MUST NOT ship generated tasking skills, and `./taskctl validate` MUST succeed when no tasking skill, skill alias or generated-asset lock is present. Removing the skills MUST NOT remove any lifecycle refusal that `taskctl` enforces.

#### Scenario: Validation without tasking skills

- **WHEN** the repository contains no tasking skill, no tasking skill alias and no `tools/tasking/generated-assets.lock.json`
- **THEN** `./taskctl validate` succeeds for an otherwise valid portfolio.

#### Scenario: Lifecycle refusal without skill text

- **WHEN** an agent without any tasking skill tries to close a done OpenSpec task whose review snapshot is not committed in `HEAD`
- **THEN** `./taskctl close prepare` refuses, as it did while the skills were present.

#### Scenario: Stale board

- **WHEN** an agent edits `docs/tasks/board.md` by hand
- **THEN** `./taskctl validate` fails and names `./taskctl generate-board` as the fix.

## ADDED Requirements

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

## REMOVED Requirements

### Requirement: REQ-SKILL-HANDOFF — Continue authorized implementation

**Reason**: The requirement constrains the text of the OpenSpec skills, which this change removes. A blinded ablation showed that the skill text did not change agent outcomes.

**Migration**: `REQ-SKILL-TASKCTL-ENFORCEMENT` covers the lifecycle. Planning-only and implementation authority follow the decision boundaries in `AGENTS.md`.

# operations/verified-deploy-source Specification

Covers: `scripts/check-verified-source.py`, `scripts/blue-green.sh`, `scripts/promote-spare.sh`

## Purpose
Slow checks run after merge, so a commit on `main` can be broken. This gate keeps such a commit away from permanent nodes.

## Requirements
### Requirement: REQ-DEPLOY-VERIFIED-SOURCE — Deploy only verified commits

`make deploy`, `make observability-deploy` and blue-green replacement, also from
fleet rotation or spare promotion, MUST refuse the checked-out commit unless
a `ci` push or manual run on `main` succeeded for exactly that commit. Missing or
unreadable evidence MUST refuse. The environments `staging`, `staging-*` and `ci-*`
MUST NOT need this evidence, because they test changes before merge. For a
replacement, both environments must be exempt. A refusal MUST NOT use up a spare
promotion code or leave a fleet rotation in flight.

Terraform apply, preview, verification, rollback, maintenance, backup, recovery and
credential targets are outside this gate. `vpnd deploy` therefore applies Terraform
before its deploy step can refuse.

#### Scenario: Main is red

- **WHEN** an operator deploys a commit whose main run failed, is pending or does not exist
- **THEN** the command stops before it changes the configuration of a node, and blue-green before it creates a server
- Test: `tests/unit/test_verified_source.py::test_unverified_commit_is_refused`

#### Scenario: Emergency replacement

- **WHEN** `DEPLOY_UNVERIFIED_SOURCE` is the full commit hash of the checkout
- **THEN** the command prints a warning and continues; every other value is refused
- Test: `tests/unit/test_verified_source.py::test_only_the_exact_commit_overrides_the_gate`

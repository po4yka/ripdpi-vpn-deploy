## Purpose

Refuse retired subscription-host settings instead of ignoring them.

## ADDED Requirements

### Requirement: REQ-SUB-BOOTSTRAP-DIR-RETIRED — Retired bootstrap directory refused

The subscription-host role MUST NOT define `subscription.bootstrap_dir` and MUST refuse a non-empty value before any host change, naming `subscription.subscription_dir` as the setting that controls the bootstrap payload location.

#### Scenario: stale key set

- **WHEN** an inventory sets `subscription.bootstrap_dir` to a non-empty path
- **THEN** the role refuses before any host change and the message names `subscription.subscription_dir`

#### Scenario: key absent

- **WHEN** an inventory does not set `subscription.bootstrap_dir`
- **THEN** the role converges as before

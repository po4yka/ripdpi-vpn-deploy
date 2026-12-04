## Purpose

Keep forbidden labels out of repository-owned identifiers and catch them in any case in the docs check.

## ADDED Requirements

### Requirement: REQ-NAMES-TECHNICAL — Operator tools use technical-signature names

Repository-owned scripts, Make targets, cron entries, workflows, data files and test files MUST NOT carry place, regulator or apparatus labels. Only the pinned name and CLI of an upstream third-party package MAY keep such a token.

#### Scenario: renamed canary still scheduled

- **WHEN** an operator reinstalls the operator crons after the rename
- **THEN** the daily canary entry calls the renamed Make target and no entry calls the old one

### Requirement: REQ-NAMES-CHECK-CASE — Label check ignores case

The docs label check MUST match place, regulator and apparatus words in any letter case in file names, headings, table cells and diagram labels.

#### Scenario: lower-case label in a table cell

- **WHEN** a current docs page has a table cell that contains a forbidden apparatus word in lower case
- **THEN** the docs label test fails and names the page and line

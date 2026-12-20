# deployment-integrity Specification

Covers: `scripts/known-good.py`, `terraform/exception/cascade-ingress/outputs.tf`, `scripts/drift-since-tag.sh`, `ansible/roles/firewall/tasks/main.yml`, `ansible/playbooks/security-audit.yml`, `ansible/playbooks/verify.yml`, `Makefile`, `vpnd/src/vpnd/runner/*`

## Purpose
Ensure deployment security and runtime lifecycle behavior remain consistent across every supported operator entry point.

## Requirements

### Requirement: REQ-AUDIT-SECRETS — Private diagnostics

The implementation MUST exclude AWG private keys and PSKs from Ansible output and exclude YAML source excerpts from malformed-secret diagnostics.

#### Scenario: Private diagnostics regression

- **WHEN** synthetic secret-bearing inputs reach normalization or parsing failures
- **THEN** neither stdout nor stderr contains those values.

### Requirement: REQ-AUDIT-POLICY — Provider plan enforcement

The implementation MUST evaluate all firewall policy namespaces, reject zero evaluations, account for port intervals and unrestricted sources, distinguish secondary IPv4 from default IPv6, and apply only the validated saved-plan snapshot.

#### Scenario: Provider plan enforcement regression

- **WHEN** a plan opens management ports through a range or default source, or an ordinary dual-stack plan is checked
- **THEN** unsafe exposure is rejected while ordinary dual-stack passes and rejected plans are never applied.

### Requirement: REQ-AUDIT-RUNTIME — Runtime network continuity

The implementation MUST preserve host DNS, enable forwarding for every enabled forwarding workload, allow XHTTP proxy egress under strict policy, implement Hysteria hopping in the firewall layer, and configure optional Hetzner guest addresses before binding.

#### Scenario: Runtime network continuity regression

- **WHEN** a supported profile exercises stub DNS, split-hop forwarding, XHTTP, port hopping or a floating IPv4 listener
- **THEN** the required runtime path is configured without granting unnecessary daemon capabilities.

### Requirement: REQ-AUDIT-LIFECYCLE — Observed service lifecycle

The implementation MUST stop and clean a disabled observability agent, activate changed runtime binaries, apply ingress certificate and authorization updates, and derive maintenance probes from effective enabled services and AWG instances.

#### Scenario: Observed service lifecycle regression

- **WHEN** a service is disabled, upgraded, revoked or maintained under a nondefault profile
- **THEN** the selected state is reconciled and verified without relying on unrelated restarts.

### Requirement: REQ-AUDIT-OPERATORS — Canonical operational entry points

The implementation MUST run all deployment and check-mode callers through the existing controller, preserve explicit secret paths and exact target limits, support fleet zone selection, initialize Terraform before validation, and compare expected versus actual drift.

#### Scenario: Canonical operational entry points regression

- **WHEN** replacement, reconverge, CI, drift or a fresh CLI deployment runs
- **THEN** the intended positive operation works with required proof inputs and unsafe or unbound inputs refuse before provider mutation.

#### Scenario: AmneziaWG device commands

- **WHEN** an operator runs `make awg-issue` or `make awg-revoke`
- **THEN** the device CLI receives the literal device name, encrypted document path, target, instance and cohort
- **AND** the command records a successful operation only after the selected peer and registry binding change together.

#### Scenario: Automated trusted fresh-node CI

- **WHEN** fresh-node CI runs with its configured trust and enrollment inputs
- **THEN** it establishes pinned public and Tailnet identity and canonical SSH ownership before deployment, without secret Terraform or cloud-init payloads or trust-on-first-use.

### Requirement: REQ-AUDIT-ROLLBACK — Validated runtime restoration

The implementation MUST share the Xray asset-location contract for rotation and rollback and validate rollback configuration before atomic publication with restoration on failed activation.

#### Scenario: Validated runtime restoration regression

- **WHEN** a rollback candidate is invalid or an activation fails
- **THEN** the prior active configuration is preserved or restored and the operation fails explicitly.

### Requirement: REQ-AUDIT-KNOWN-GOOD — Known-good tag from per-node verification

The implementation MUST record a verification receipt for each selected `vpn` host only after `make verify` and its `source-drift` pass, and `make tag-known-good` MUST tag HEAD only when every `vpn` host of every inventory in `KNOWN_GOOD_INVENTORIES` has a receipt for the checked-out revision and deployable digest younger than `KNOWN_GOOD_MAX_AGE_HOURS`. The drift report MUST list only commits since that tag that change deployable paths.

The inert cascade ingress root MUST expose an empty `server_instance_sha256`. An empty value MUST NOT qualify as a server identity.

Version 2 receipts MUST bind the alias to a digest of the provider, environment, server instance digest, primary address and service address. The tag MUST identify the verified fleet by digest. The controller MUST check all receipts before it accepts an existing tag.

#### Scenario: The exception root is inert

- **WHEN** the root has no provisioned instance
- **THEN** it declares the same output names as all provider roots and returns an empty instance digest.
- Test: tests/unit/test_cascade_terraform_gate.py::test_isolated_root_has_fixed_provider_neutral_output_contract

#### Scenario: A node retains its alias after replacement

- **WHEN** a provider replaces the instance or either address changes at the same revision
- **THEN** the old receipt and tag cannot certify the replacement. The operator must verify the new identity.

#### Scenario: Two inventories assign conflicting identities to one alias

- **WHEN** one alias resolves to different node identities in two selected inventories
- **THEN** tagging refuses before it can count the two nodes as a single verification.

#### Scenario: One node lacks a receipt

- **WHEN** one `vpn` host of a listed inventory has no receipt, a stale receipt, or a receipt for another revision or digest
- **THEN** no tag is created and the refusal names that host.

#### Scenario: A split-hop pair is included

- **WHEN** the operator adds the pair's rendered inventory to `KNOWN_GOOD_INVENTORIES`
- **THEN** the pair's `vpn` hosts are required before the tag is created.

#### Scenario: Documentation commits after the tag

- **WHEN** only documentation or task-record commits follow the latest tag
- **THEN** the drift report lists no intentional drift.

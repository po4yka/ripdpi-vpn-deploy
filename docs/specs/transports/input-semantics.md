# transport/input-semantics Specification

Covers: `scripts/transport_semantics.py`, `scripts/validate-secrets.py`, `scripts/validate-ansible-extra-vars.py`, `scripts/opslib/ansible_extra_vars.py`, `ansible/playbooks/tasks/transport-input-preflight.yml`, `ansible/roles/xray/molecule/default/converge.yml`, `scripts/check-singbox-client-compatibility.py`

## Purpose
Provide observable, testable guarantees for reject incoherent transport inputs before runtime mutation across accepted inputs, successful operation, failure and retained authority.
## Requirements
### Requirement: REQ-PROTO-INPUT-COHORT — Complete cohort membership

The implementation MUST require explicit, nonempty and valid client references for each enabled REALITY cohort before rendering or publishing any runtime.

#### Scenario: Accepted cohort renders

- **WHEN** a complete cohort names unique existing clients
- **THEN** the actual renderer and pinned Xray parser accept it

#### Scenario: Missing or invalid references refuse

- **WHEN** clients is absent, empty, duplicated or contains an unknown device
- **THEN** preflight fails before any install, restart or configuration write

### Requirement: REQ-PROTO-INPUT-AWG — Shared AWG relationships

The implementation MUST apply the same effective-instance parameter, interface-name and peer-address relationship checks in schema/preflight, enrollment, server rendering, bundle and liveness consumers.

#### Scenario: Valid custom and multi-instance inputs

- **WHEN** distinct headers and ordered junk bounds describe unique valid peer addresses
- **THEN** all consumers accept the same effective values

#### Scenario: Invalid relationships refuse early

- **WHEN** junk bounds invert, headers collide, names violate grammar or issued address claims collide
- **THEN** validation names the categorical field and no host or credential mutation occurs

### Requirement: REQ-PROTO-INPUT-HYSTERIA — Masquerade agreement

The implementation MUST accept only the supported owned HTTPS proxy masquerade contract across schema, role preflight and installed validation.

#### Scenario: Owned proxy passes

- **WHEN** proxy masquerade points at the validated served canonical origin
- **THEN** the rendered candidate passes actual configured validation

#### Scenario: Unsupported mode refuses consistently

- **WHEN** a document requests 404, file, string or an unowned origin
- **THEN** schema/preflight rejects it before publication rather than failing after installation

### Requirement: REQ-PROTO-INPUT-PRIVACY — Private validation diagnostics

The implementation MUST validate field relationships without disclosing passwords, private keys, peer material or bearer identifiers in errors and preserve the arm64 floor.

#### Scenario: Synthetic sensitive values fail

- **WHEN** a malformed document contains distinctive credential markers
- **THEN** stdout/stderr contain only categorical field diagnostics and no marker

#### Scenario: Floor remains enforced

- **WHEN** any source proposes nonzero S3 or S4 without a verified floor
- **THEN** all affected consumers refuse and the floor policy is unchanged

### Requirement: REQ-REALITY-KEY-PAIR — Validate the public key before publication

Strict secrets validation, REALITY preflight and profile export MUST check the canonical unpadded base64url encodings and compare the supplied public key with the X25519 public key derived from the server private key. Diagnostics MUST omit both keys. Only example validation may accept a pair of placeholders.

#### Scenario: Two valid keys come from different generations

- **WHEN** the public key belongs to another server key pair
- **THEN** validation and private export refuse before use
- Test: tests/unit/test_secrets_schema.py::test_strict_reality_pair_and_private_export_refuse_invalid_keys

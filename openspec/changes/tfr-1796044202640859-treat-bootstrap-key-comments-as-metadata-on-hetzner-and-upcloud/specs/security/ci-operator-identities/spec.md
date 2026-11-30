## Purpose

Keep every CI identity distinct and revocable alone, and keep node bootstrap
identity limited to the administrator name and the first key's algorithm and
body on every provider root, so that metadata edits never plan a node
replacement.

## MODIFIED Requirements

### Requirement: REQ-CIID-SEPARATE — Every CI identity is distinct and revocable alone

CI MUST use its own age recipient, admin SSH key, Tailnet identities and provider tokens. No CI identity MUST equal an operator identity. Revoking one CI identity MUST NOT require changing the operator's identities or any other CI identity.

#### Scenario: Revoke the CI SSH key

- **WHEN** the CI public key is removed from `admin_ssh_public_keys` and `deploy` runs
- **THEN** the key is absent from every node's admin `authorized_keys` and the operator key still logs in

#### Scenario: Edit bootstrap key metadata

- **WHEN** only the comment or the trailing whitespace of the first administrative SSH key changes for a Hetzner, UpCloud, Vultr or Scaleway node
- **THEN** the existing server and any registered provider key keep their IDs
- **AND** a change to the key algorithm or body still refuses the plan, so the operator provisions a replacement node
- **AND** a legacy full-line digest can be updated only after comparison with the existing bootstrap identity

#### Scenario: Revoke the CI age recipient

- **WHEN** the operator removes the CI recipient, updates recipients, rotates each affected document's SOPS data key and then replaces exposed credentials
- **THEN** neither the removed identity nor a data key recovered from a historical fixture can decrypt the replacement values, and the operator can decrypt them

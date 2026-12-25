# security/revocation-and-pinned-delivery Specification

Covers: `scripts/emit-bundle.sh`, `scripts/client_delivery_identity.py`, `ansible/playbooks/rollback-config.yml`, `ansible/playbooks/rotate-credentials.yml`, `ansible/playbooks/tasks/revoked-identity-preflight.yml`, `ansible/roles/runtime-release/files/device_identity_ledger.py`, `scripts/device_identity_digests.py`

## Purpose
A revoked device credential stays unusable across rollback and share bundles, device payloads go only to hosts with a pinned identity, and removing a secrets recipient ends that recipient's access to later versions.

## Requirements

### Requirement: REQ-SEC-RPD-ROLLBACK-REVOCATION — Refuse a configuration rollback that re-admits a client

The `config` rollback action MUST refuse when a revocation is recorded for the accepted runtime, or when the previous configuration contains a client identity that the accepted configuration does not contain. The refusal MUST leave the running configuration unchanged.

#### Scenario: Previous configuration holds a removed client

- **WHEN** the accepted configuration has no entry for a client identity and the previous configuration has one
- **THEN** the rollback exits with a refusal and the accepted configuration stays in place

#### Scenario: Same client set

- **WHEN** the previous and accepted configurations hold the same client identities
- **THEN** the rollback proceeds through the ordinary transaction

### Requirement: REQ-SEC-RPD-DOCUMENT-REVOCATION — Refuse a secrets document that re-admits a revoked device

Each node MUST keep SHA-256 digests of the device identities that it admitted and of the identities that were revoked. Before the first role runs, `site.yml` MUST compare the selected secrets document with these digests and with the revoked subscription tokens on the node. It MUST refuse a document that admits a revoked identity, that admits a revoked device without a later `issued_at`, or that drops a revoked token. There is no override. It MUST also refuse a document that retires a device with an `issued_at` that is missing or earlier than the one in the last accepted document, because that document is older than the return of the device. An identity is recorded as revoked when `client_registry` gives the device the status `revoked` or `burned`. The credential rotation playbook does not make this comparison ([open work](../../backlog.md#check-revoked-identities-in-the-credential-rotation-playbook)). The ledger, the output and the refusal MUST NOT contain a credential or a device name in clear text. Server credentials are not compared, so a planned server rotation can return to its previous document.

#### Scenario: Older document after a revocation

- **WHEN** a node deployed a document that marks a device as revoked or burned, and an operator deploys a document from before the revocation
- **THEN** the deploy stops with `revoked-identity-readmitted` before any change, for each transport that held the device
- Test: tests/unit/test_device_identity_ledger.py::test_document_older_than_a_revocation_is_refused_for_each_transport
- Test: tests/unit/test_device_identity_ledger.py::test_ansible_preflight_records_then_refuses

#### Scenario: Revoked token dropped from the document

- **WHEN** the node holds a revoked token hash that the document does not list
- **THEN** the deploy stops with `revoked-token-readmitted` before any change
- Test: tests/unit/test_device_identity_ledger.py::test_revoked_token_cannot_leave_the_deny_list

#### Scenario: Older document with another issue time

- **WHEN** the older document has a different `issued_at` for the revoked device, or no registry entry for it
- **THEN** the deploy stops with `revoked-identity-readmitted`
- Test: tests/unit/test_device_identity_ledger.py::test_revoked_device_is_refused_for_every_earlier_issue_time

#### Scenario: Older document retires a returned device

- **WHEN** a revoked device returned with new material, and an operator deploys the document that revoked it
- **THEN** the deploy stops with `returned-device-retired-again`, and the new material stays valid
- Test: tests/unit/test_device_identity_ledger.py::test_old_document_cannot_retire_a_device_that_returned

#### Scenario: Revocation after a planned rotation was reversed

- **WHEN** a rotation gave each device a later `issued_at`, the previous document was deployed again, and a device is then revoked
- **THEN** the revocation deploys, because the node compares with the last accepted document
- Test: tests/unit/test_device_identity_ledger.py::test_device_can_be_revoked_after_a_reversed_rotation

#### Scenario: Revocation of one device after a transport was removed

- **WHEN** a transport was removed in an earlier deploy, another device is then revoked, and the transport returns with its old credentials
- **THEN** the deploy continues, because the other devices were not revoked
- Test: tests/unit/test_device_identity_ledger.py::test_revocation_does_not_retire_what_an_earlier_deploy_removed

#### Scenario: Planned rotation returns to the previous document

- **WHEN** no device and no token was revoked between two documents
- **THEN** the previous document deploys
- Test: tests/unit/test_device_identity_ledger.py::test_planned_rotation_can_return_to_the_previous_generation

### Requirement: REQ-SEC-RPD-SHARE-REVOCATION — Stop serving a share bundle when its token is revoked

After a token is revoked, the share route for that token MUST NOT return any file, in the normal convergence and in the retained-publisher revocation flow. A revoked token MUST NOT receive a bundle while it is still declared. A bundle whose token is not revoked MUST stay when a later run does not declare it.

#### Scenario: Revoked token

- **WHEN** the operator revokes a token that has a share bundle
- **THEN** a request for any file of that bundle returns the same response as an unknown token

#### Scenario: Declared and revoked

- **WHEN** a run declares a bundle for a token that is in the revoked list
- **THEN** no bundle directory exists for that token after the run

#### Scenario: Retained bundle

- **WHEN** a bundle exists on the host, its token is not revoked, and the run declares no bundles
- **THEN** the bundle stays

### Requirement: REQ-SEC-RPD-PINNED-PAYLOAD-SSH — Send device payloads only over pinned SSH

An SSH call that carries a device payload MUST ignore the user's SSH configuration, MUST use strict host-key checking against the operator's pinned file, and MUST disable agent forwarding. It MUST fail before it sends data when the host key is absent or different.

#### Scenario: Unknown host key

- **WHEN** the subscription host key is not in the pinned file
- **THEN** issuance fails and no payload is sent

#### Scenario: Permissive user configuration

- **WHEN** the user's SSH configuration accepts new keys and forwards the agent
- **THEN** the issuance call still requires the pinned key and forwards no agent

### Requirement: REQ-SEC-RPD-MIRROR-IDENTITY — Pin the mirror source and separate its user

The subscription mirror MUST verify a remote build worker against a host key supplied in secrets and MUST refuse a first-use key. Operator options MUST NOT be able to change host-key or forwarding behaviour. The mirror key, the pinned host key and the backup password MUST belong to a user that is not the internet-facing service user, and the service user MUST NOT be able to read them. The published payload MUST still be owned by the service user.

#### Scenario: Mirror enabled without a host key

- **WHEN** the mirror is enabled with a remote rsync source and the host-key secret is empty
- **THEN** the role fails before it installs the mirror

#### Scenario: Operator option that weakens the pin

- **WHEN** `mirror.ssh_opts` sets a host-key or forwarding option
- **THEN** the role fails before it installs the mirror

#### Scenario: Service user reads the mirror key

- **WHEN** the internet-facing service user opens the mirror key file
- **THEN** the read is denied

### Requirement: REQ-SEC-RPD-DATA-KEY-ROTATION — Rotate the data key when recipients change

`rotate-secrets.sh` MUST rotate the SOPS data key in the same locked transaction as the recipient update. It MUST fail without a partial result when the rotation fails.

#### Scenario: Recipient removed

- **WHEN** the operator removes a recipient and runs the rotation
- **THEN** the file has a new data key and the removed recipient cannot decrypt it

#### Scenario: Rotation failure

- **WHEN** the data-key rotation fails after the recipient update
- **THEN** the script exits non-zero and restores the file to its state before the run

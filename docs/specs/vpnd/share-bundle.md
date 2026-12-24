# vpnd/share-bundle Specification

Covers: `vpnd/src/vpnd/commands/share.py`, `vpnd/src/vpnd/pages/*`, `vpnd/src/vpnd/protected_file.py`

## Purpose
Define correctness and permission requirements for vpnd-generated recipient bundles so a shared bundle is always usable and never exposes the bearer token through file modes or crash residue.

Preserve private atomic recipient outputs and clarify temporary-file ownership
so the Python migration does not delete another writer's artifacts.

## Requirements
### Requirement: REQ-SHARE-TOKEN-VALIDITY — Non-empty base64url token gate

The share command MUST reject a subscription token that has fewer than 16 or more than 64 characters or contains characters outside [A-Za-z0-9_-] before constructing any URL, regardless of whether the token arrived via stdin or a token file.

#### Scenario: Empty stdin token

- **WHEN** the operator pipes zero bytes or whitespace only through --token-stdin
- **THEN** the command exits nonzero naming the token source and writes no bundle files

### Requirement: REQ-SHARE-HOST-RESOLUTION — Recorded publisher origin required

The share command MUST build every link from the HTTPS origin in `client_registry.<device>.subscription_origin`, not from a server name of the selected node. If that origin is missing or invalid, the command MUST fail with an error that names the subscription origin and MUST NOT produce a bundle containing placeholder hosts.

#### Scenario: Grant without a publisher origin

- **WHEN** the decrypted secrets contain the client's grant but no valid `subscription_origin`
- **THEN** the command exits nonzero naming the subscription origin and creates no bundle directory
- Test: vpnd/tests/test_share_command.py::test_missing_or_unsafe_grant_origin_fails_before_creating_a_bundle

### Requirement: REQ-SHARE-BUNDLE-PERMS — Crash-safe 0600 bundle writes

Every regular bundle file, including QR SVGs, MUST be created through a unique
mode-0600 temporary file, synced and atomically renamed. The bundle directory
MUST be mode 0700. A failed write MUST remove only the temporary file owned by
that invocation. Unrelated stale or concurrent temporary files MUST remain
intact and MUST NOT prevent a subsequent successful write.

#### Scenario: Re-run after interrupted share

- **WHEN** an earlier invocation left a temporary file behind
- **THEN** a new invocation uses its own unique temporary name, succeeds with private output modes and preserves the unrelated leftover

#### Scenario: Write failure mid-bundle

- **WHEN** a bundle write fails during generation
- **THEN** the command exits nonzero and removes its own incomplete temporary file without deleting another writer's files

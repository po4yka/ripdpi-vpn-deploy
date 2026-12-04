# Change: Build the operator-certificate listener list from role declarations

Task ID: `ANS-1796396521355533`

## Why

`ansible/playbooks/tasks/tls-identity-preflight.yml` refuses a production address that shows a borrowed REALITY certificate beside a listener that shows the operator certificate. The list of such listeners is a literal pair: Hysteria on `hysteria_port` and nginx-xhttp on `nginx_xhttp_public_port`. A role that serves the operator certificate on another listener is not in the list, so the guard passes on an address that presents two unrelated TLS identities.

## What Changes

- Each role that presents the operator certificate on a public listener declares that listener (protocol, port, enable predicate) in one place that the preflight can read.
- The preflight builds `_tls_identity_operator_listeners` from the declarations of the enabled roles.
- A test fails when a role renders the operator certificate path without a declaration.

## Capabilities

### New Capabilities

- `security/operator-tls-listener-declaration`: declared operator-certificate listeners feed the two-identity guard.

### Modified Capabilities

- None.

## Impact

- Ansible: `ansible/playbooks/tasks/tls-identity-preflight.yml`, the defaults of the roles that serve the operator certificate, `ansible/CLAUDE.md`.
- Tests: the preflight tests in `tests/unit/`.

## Context

The preflight reads variables only and contacts no service. Site pre-tasks and the enabled Xray, Hysteria and nginx-xhttp roles import it. Its listener list is a literal of two entries.

## Goals / Non-Goals

- Goal: the guard counts every enabled listener that presents the operator certificate.
- Non-goal: changing the refusal conditions, the `tls_identity_exception` input or the `reality_target_network` values.

## Decisions

- Each serving role declares its listener as a role default (protocol, port variable, enable toggle). Rejected: deriving the list from the public listener manifest, because the manifest does not record which certificate a listener presents.
- The preflight reads the declarations of all roles whose toggle is on. A static import already exposes role defaults to the preflight.
- A test scans role templates and tasks for the operator certificate path and requires a declaration for each role it finds.

## Contracts and ownership

- `ansible/playbooks/tasks/tls-identity-preflight.yml`, the defaults of the serving roles, `ansible/CLAUDE.md`, the preflight tests. One writer.

## Risks / Trade-offs

- A role added later may present the certificate through a path the scan does not match -> the scan matches the shared certificate directory variable, not one file name.

## Migration Plan

Forward only. Hosts that pass today and expose no other operator-certificate listener keep passing. Rollback reverts the change.

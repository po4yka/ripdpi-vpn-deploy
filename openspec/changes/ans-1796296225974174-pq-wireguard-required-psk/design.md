## Context

See `proposal.md`. The templates guard `PresharedKey` with a non-empty test (`ansible/roles/cascade-ingress/templates/cascade-ingress.conf.j2:14`, `ansible/roles/cascade-egress/templates/cascade-egress.conf.j2:10`, `ansible/roles/split-hop-ingress/templates/split-hop-ingress.conf.j2:10`, `ansible/roles/split-hop-egress/templates/split-hop-egress.conf.j2:22`). Every role default and every Molecule converge fixture sets an empty key. The schema already has an `awg_key` definition that the `awg0` peers use for their required preshared key.

## Goals / Non-Goals

- Goal: no cascade or split-hop tunnel runs without a preshared key.
- Non-goal: post-quantum key exchange inside WireGuard; the preshared key is the standard mitigation.
- Non-goal: key rotation automation; rotation uses the existing secrets workflow.

## Decisions

- Reuse the `awg_key` schema definition for the four fields. Rejected: a new pattern, which would duplicate the existing one.
- Remove the empty defaults, so that a missing secret fails at validation instead of rendering a tunnel without a key.
- Both cascade roles read the same `cascade_secrets` object, so their keys match by construction. Split-hop has two objects; `scripts/validate-secrets.py` compares their `preshared_key` values when both are present in one document. If an implementation finds them in separate documents, the comparison moves to the deploy preflight that admits both nodes. Rejected: a runtime handshake probe, which finds the mismatch only after a deploy.
- Generate new keys with 32 bytes from a cryptographic random source, as `scripts/awg_client.py` does for peers.

## Contracts and ownership

- Secrets: `secrets/schema.json`, `scripts/validate-secrets.py`, `secrets/prod.secrets.example.yaml`.
- Ansible: `ansible/roles/cascade-ingress/`, `ansible/roles/cascade-egress/`, `ansible/roles/split-hop-ingress/`, `ansible/roles/split-hop-egress/`, their defaults, templates and Molecule fixtures.
- Snapshots: the render goldens of the four templates.

## Risks / Trade-offs

- A deploy with an old secrets file fails validation → intended; the error names the field, and the migration plan adds the key first.
- Both sides must change together, or the tunnel stops → deploy both nodes in one transaction and verify the handshake before traffic moves.

## Migration Plan

1. Land the schema, template, default and fixture changes with tests.
2. For each existing tunnel, add one new key to both sides' secrets through SOPS.
3. Deploy both sides in one transaction; verify the handshake and data path on staging, then on the live pair.

Rollback: restore the previous role version; the key in the secrets file is then ignored by the old optional template and the tunnel keeps working.

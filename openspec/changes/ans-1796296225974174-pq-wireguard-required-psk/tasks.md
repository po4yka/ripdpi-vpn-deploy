# ANS-1796296225974174: Require a preshared key on cascade and split-hop WireGuard tunnels

## Objective

Every cascade and split-hop WireGuard tunnel carries a valid preshared key that both sides share; a missing, empty, malformed or mismatched key fails before any node changes.

## Ownership

`secrets/schema.json`, `scripts/validate-secrets.py`, `secrets/prod.secrets.example.yaml`, and the four roles `cascade-ingress`, `cascade-egress`, `split-hop-ingress`, `split-hop-egress` with their goldens and Molecule fixtures. Step 4 touches secrets and nodes and needs operator authorization. One writer.

## Execution

- [ ] ANS-1796296282519993 Require a valid preshared key in the three tunnel secret objects of the schema and the example secrets, with refusal tests #feature @item:ANS-1796296225974174
- [ ] ANS-1796296304211058 Render PresharedKey unconditionally in the four tunnel templates and remove the empty defaults, with snapshot and Molecule fixtures #feature @item:ANS-1796296225974174
- [ ] ANS-1796296329425389 Refuse different split-hop ingress and egress preshared keys, with a test #feature @item:ANS-1796296225974174
- [ ] ANS-1796296352742710 Add keys to existing tunnel secrets and verify the handshake on a staging pair before the live pair #feature @item:ANS-1796296225974174

## Verification

Planning: `./taskctl validate`, strict OpenSpec validation and `make docs-check`. Implementation: the secrets validation tests, `make snapshot-check`, `make molecule-test ROLE=<role>` for the four roles, then `make check`. Staging: a handshake and data path through a staging tunnel pair with the key.

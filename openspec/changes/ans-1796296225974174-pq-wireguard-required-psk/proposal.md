# Change: Require a preshared key on cascade and split-hop WireGuard tunnels

Task ID: `ANS-1796296225974174`

## Why

The node-to-node WireGuard tunnels of `cascade-ingress`, `cascade-egress`, `split-hop-ingress` and `split-hop-egress` render `PresharedKey` only when the secret is not empty, and every default is empty. `secrets/schema.json` types the four fields as plain strings with no minimum length. Without a preshared key, the tunnel key agreement is Curve25519 only, so a recording adversary can decrypt the inter-node traffic later after a break of X25519. These tunnels carry all client traffic of their cohort.

A WireGuard preshared key mixes a 256-bit symmetric secret into the handshake. The tunnel then stays confidential while that secret stays secret, even if X25519 breaks. The client-facing `awg0` peers and the real-VPS AmneziaWG NAT already require one (inventory of SEC-1796287450681858).

## What Changes

- BREAKING: the four tunnel secrets require a valid preshared key; an empty or malformed key fails schema validation.
- The four templates render `PresharedKey` unconditionally.
- The ingress and egress sides of one tunnel must carry the same key; a check refuses a mismatch.

## Capabilities

### New Capabilities

- `security/pq-tunnel-preshared-keys`: required preshared keys on node-to-node WireGuard tunnels.

### Modified Capabilities

- None.

## Impact

- Secrets schema: `cascade_secrets`, `split_hop_ingress_secrets` and `split_hop_egress_secrets` in `secrets/schema.json`, `scripts/validate-secrets.py` and `secrets/prod.secrets.example.yaml`.
- Ansible: the four roles' defaults, templates and Molecule converge fixtures.
- Operations: existing secrets files for these tunnels need a new key on both sides before the next deploy.
- Clients: none; these tunnels are node to node.

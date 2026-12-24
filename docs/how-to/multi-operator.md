# Multi-operator RBAC

> **Status:** Current · **Type:** how-to · **Tier:** TACTICAL · **Reviewed:** 2026-11-05

The v1 model assumes one operator (or one trusted operator-set sharing the same age recipients). Larger deployments need finer separation: the subscription-operator should not be able to decrypt the REALITY private key; CI bots should not be able to decrypt the audit log; staging-dev access should not extend to prod.

SOPS already supports this via per-file `creation_rules` in `.sops.yaml`. This page shows the working shape.

## The split

```
                      decrypt scope
─────────────────────  ───────────────────────────────────────────
operator (full fleet)  every *.sops.yaml + own audit.log.age records
staging-dev            staging.secrets.sops.yaml only
subscription-operator  subscription.secrets.sops.yaml only
CI bot (staging)       staging.secrets.sops.yaml only
```

The split is enforced by listing only the recipients allowed to decrypt a given path. SOPS will refuse to decrypt for any other key.

## Schema layout

For the multi-operator split to be meaningful, separate the secrets schema into per-scope files:

```
~/.config/vpn-provision/
  prod.secrets.sops.yaml          xray.* / hysteria.* / amneziawg_*
  subscription.secrets.sops.yaml  subscription.* / bootstrap tokens
  staging.secrets.sops.yaml       same shape as prod, staging cohort
  audit.log.age                   audit-log.sh writes here
```

The subscription-only file carries:

```yaml
subscription:
  port: 8444
  server_name: "sub.example.com"
  cert_pem: ...
  key_pem: ...
  rate_limit: "5r/m"
  rate_burst: 20
  revoked_tokens: []
  ...
```

The transport-host file carries everything else. Each deploy run loads one file through `VPN_SECRETS_FILE` (see role scoping below). A subscription-host operator only ever decrypts the subscription file.

## Setting it up

1. Each operator generates an age key (software via `age-keygen`, or hardware-backed via `scripts/setup-yubikey-age.sh`). Public recipient is shared with the central operator who curates `.sops.yaml`.
2. Copy `secrets/.sops.yaml.example` to `~/.config/vpn-provision/.sops.yaml` and replace the placeholders with real recipients per scope.
3. Re-encrypt existing blobs:
   ```bash
   for f in ~/.config/vpn-provision/*.sops.yaml; do sops updatekeys -y "$f" && sops rotate --in-place "$f"; done
   ```
   `sops updatekeys` alone keeps the data key, so a removed recipient could still decrypt every later version. `scripts/rotate-secrets.sh` runs both steps for one file and restores the file when either step fails.
4. Verify each operator can decrypt only what they should:
   ```bash
   # As subscription-operator with no prod recipient:
   # MUST fail
   sops --decrypt prod.secrets.sops.yaml
   # MUST succeed
   sops --decrypt subscription.secrets.sops.yaml
   ```

## Role scoping at deploy time

One `site.yml` run loads one secrets file, the path in `VPN_SECRETS_FILE`, for every host that it selects. An inventory variable cannot change this path. Decrypt and deploy each host in a separate run, with its own `SOPS_FILE` and `ANSIBLE_LIMIT`. Mark the subscription host in the inventory:

```ini
# Private inventory. render-inventory.sh does not write vpn_subscription_only,
# so add it again after each render.
[vpn]
vpn-prod-01 ansible_host=…
vpn-sub-01 ansible_host=… vpn_subscription_only=True
```

The play's role list checks `vpn_subscription_only` (default `false`) and skips transport roles (xray, hysteria, amneziawg) when true. The mechanism is documented in [subscription host separation](subscription-host-separation.md).

## Audit boundaries

- `audit-log.sh append` encrypts each record to one recipient: the public key in the caller's own `AGE_KEY` file. Each operator can read back only the records that they wrote. A shared log file does not let the full-fleet operator read the records of other operators.
- The audit log is a sequence of separate age messages, not a SOPS document, so `sops updatekeys` cannot change its recipients. Before you retire an age key, use `make audit-log` to read the records written with it. After the key is lost, those records are unrecoverable.

## Hard rules

- NEVER commit a real `.sops.yaml` into this repo. The `secrets/.sops.yaml.example` file is the template; the live `.sops.yaml` lives at `~/.config/vpn-provision/.sops.yaml` on each operator's workstation.
- Audit the recipient list every time an operator's hardware token is replaced or a workstation is reprovisioned.
- When a recipient is removed, treat all data they had decrypt access to as "they may still have a plaintext copy on disk" — rotate per [secrets operations](../reference/secrets.md).

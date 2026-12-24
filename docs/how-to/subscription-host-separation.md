# Subscription delivery host separation

> **Status:** Current · **Type:** how-to · **Tier:** TACTICAL · **Reviewed:** 2026-11-05

The `subscription-host` role can run on the same VPS as the transport (xray / hysteria / amneziawg) — that's the v1 default. For tighter operator separation, run subscription on a dedicated VPS with no transport surface at all. Closes the [subscription plane](../reference/subscription-plane.md) gap "Delivery host separate from VPN node".

## What gets separated

The dedicated host runs **only**:

  * `baseline`
  * `firewall` (`subscription_port`, default 8444, for /sub/ + bootstrap)
  * `subscription-host`
  * `monitoring` / `watchdog` / `backup` if you want them

It does NOT run any transport or research role, for example:

  * `xray`, `geodata`, `nginx-xhttp`, `naive`
  * `hysteria`, `amneziawg`
  * `warp-outbound`, `honeypot`, `policy-ratelimit`

The transport VPS keeps every transport role, drops `subscription-host` (or keeps it disabled).

## How the site playbook decides

A new inventory variable `vpn_subscription_only` gates every transport-class role. Set it on the subscription host's line in the `[vpn]` section. `make inventory` does not write this variable, so add it again after each render. The inventory parser accepts only `[vpn:vars]` and `[observability:vars]` as variable sections, and it refuses host variables in a `vpn-*` cohort section:

```ini
# ansible/inventory/generated.ini

[vpn]
vpn-prod-01 ansible_host=…   # transport VPS
vpn-sub-01 ansible_host=… vpn_subscription_only=True   # subscription VPS
```

`ansible/playbooks/site.yml` reads `vpn_subscription_only` on each host and:

  * skips every transport role for hosts where it's true
  * runs the subscription-host role unconditionally when it's true (its `subscription_host_role_enabled` is true when either `vpn.enable_subscription_host` or `vpn_subscription_only` is true)

The transport host plays exactly as it did before — no behaviour change unless you explicitly set the var.

## Operator workflow

1. Provision two VPSes as two separate `PROVIDER`/`ENV` environments, each with its own state. One provider root environment manages one server.
2. Tag them in the inventory as above.
3. Use the multi-operator SOPS split from `docs/how-to/multi-operator.md` so the subscription operator only decrypts `subscription.secrets.sops.yaml`. The transport operator sees only `prod.secrets.sops.yaml`.
4. Follow [the deploy runbook](deploy.md) one time for each host. Set `ANSIBLE_LIMIT` to the host alias and `SECRETS_FILE` to the decrypted file of that host. One run loads one secrets file for all its hosts and ignores a `vpn_secrets_file` inventory variable.
5. Operators on `vpn-sub-01` can `make issue-bootstrap` without ever touching the REALITY private key.

## Bandwidth between hosts

The subscription host needs to fetch per-device payloads that the transport host generates. Options:

  * Build the payload on the operator workstation (existing `scripts/emit-singbox.sh`) and scp to the subscription host via `scripts/issue-bootstrap.sh`. This is the v1 default and stays the simplest path.
  * For continuous-issuance scenarios, the subscription host can PULL the hashed-on-disk payload tree (`{{ subscription.subscription_dir }}`, default `/var/lib/vpn-subscription`, holding atomic `sub/<hash>.document` files and legacy `sub/` or `bootstrap/` payload/`.meta` pairs) from a build worker on a timer. This is the **continuous payload mirror** — opt-in via `subscription.mirror.enabled` (default `false`). A systemd oneshot (`vpn-sub-mirror.service`, `User=vpn-bootstrap`) driven by `vpn-sub-mirror.timer` (`OnUnitActiveSec={{ subscription.mirror.interval }}`, default `5min`) runs the pull and re-asserts the role's perm model (dir `0700` / file `0600`, owned `vpn-bootstrap:vpn-bootstrap`) so the loopback Python service can read what landed.

    Two backends, selected by `subscription.mirror.backend`:

      * `rsync` (default): `rsync -az --delete` over ssh from `subscription.mirror.source` using a pull key (`subscription.mirror.ssh_key`, rendered to `ssh_key_path`, default `/etc/vpn-subscription/mirror_ssh_key`). A remote source needs `subscription.mirror.ssh_known_hosts`, the build worker's host key in `known_hosts` format: the pull checks it strictly and never trusts a key on first use. `ssh_opts` admits only a port (`-p 2222`); the role fixes the host-key and forwarding options, and an `rsync://` source is refused because it has no host authentication.
      * `restic`: `restic restore latest` from `subscription.mirror.restic_repo` (subtree `restic_snapshot_path`), password from `subscription.mirror.restic_password`.

    The mirror is an **outbound pull only** — it opens no new public surface and preserves the host's loopback-only serving posture. The pull (`vpn-sub-mirror-fetch.service`) runs as its own `vpn-sub-mirror` user, which alone can read the pull key, the pinned host key and the restic password. The publisher (`vpn-sub-mirror.service`) runs as the delivery service user, starts only after a successful pull and publishes its own copy of the fetched tree, so a compromise of the internet-facing service does not expose the build worker credentials. The pull runs exclusively inside the timer-driven unit, so it stays idempotent across Ansible converges (config files only). Mind the bandwidth + freshness trade-off: a shorter `interval` keeps the host fresher at the cost of repeated transfers.

## What this does not buy you

  * Hiding the subscription host from a DPI operator who already knows the transport host's IP. The subscription host is still a public HTTPS endpoint with its own IP, vulnerable to the same IP-reputation analysis as the transport.
  * Plausible deniability — both hosts share a fingerprint vector (operator's OPSEC, common ASN if not split, etc.).

What it does buy you is **operator-side blast radius**: a compromised subscription operator's workstation doesn't expose the REALITY private key or any transport credentials.

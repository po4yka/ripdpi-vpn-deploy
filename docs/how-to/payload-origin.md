# Run the payload probe origin

> **Status:** Current · **Type:** how-to · **Tier:** TACTICAL · **Reviewed:** 2026-11-30

## Purpose and scope

The payload origin is one dedicated non-VPN host that serves `https://<name>/__throttle_probe` from `scripts/serve-payload-probe.py`. Protocol-liveness `probe_url` ([protocol-liveness.md](../reference/protocol-liveness.md#configuration)), the watchdog bulk canary (`watchdog_secrets.reality_probe_bulk_url`) and [`make probe-payload-throttle`](payload-throttle.md) use it. This page takes the host from an empty Hetzner environment to a verified probe URL with `ansible/playbooks/payload-origin.yml`, which runs `baseline`, `firewall`, `tailnet-management` and `payload_origin`, and no VPN role.

Do not put the origin on a VPN node. The liveness direct control also reaches `probe_url`, so an origin on the node under test hides an address block, and an ordinary node deploy needs the origin before it can install one. The host holds no fleet secret: its only private state is the ACME account and certificate key.

## Terraform environment

Use the Hetzner provider root with `ENV=prod` (no VPN node uses Hetzner in production). Keep the tfvars in the ops repository at `config/tfvars/hetzner/prod.tfvars`. The values that differ from a VPN node:

```hcl
server_name       = "payload-origin-1"
server_type       = "cx23"
image             = "debian-13"
enable_ipv6       = true
build_env         = "prod"
public_listeners = [
  { name = "payload-origin-https", protocol = "tcp", port = 443 },
  { name = "payload-origin-http", protocol = "tcp", port = 80 },
]
allowed_ssh_cidrs = ["<one stable operator source>/32"]
admin_ssh_public_keys = ["<CI deploy key>", "<operator key>"]
```

Hetzner refuses a public key that the project already holds, and the root registers only the first `admin_ssh_public_keys` entry with the provider. When another root in the same project (the egress node) already registered the operator key, put a different key first; cloud-init still installs every key in the list. A cx23 with its primary IPv4 and IPv6 costs EUR 6.49 a month (Hetzner console, 2026-11).

`enable_ipv6` gives the host the address for the `AAAA` record; the AmneziaWG probe needs a hostname, and dual-stack lets every node exit reach it.

The playbook renders the guest firewall from the same two entries, so a different `public_listeners` list leaves the provider edge and the guest out of step. Run `make plan PROVIDER=hetzner ENV=prod`, review the changes, set `reviewed_plan` to the printed approval value, and run `make apply PROVIDER=hetzner ENV=prod TF_PLAN_APPROVAL="$reviewed_plan"` with that value, then pin the new ed25519 host key from an independent source. The cloud-init fingerprint block in the Hetzner web console is the first choice, but it scrolls off once the login prompt and later kernel messages redraw the screen, and Debian 13 has no console scrollback. Without it, scan the key from two network vantages: `ssh-keyscan -t ed25519` from the operator machine, and the same scan from an existing managed node over its pinned Tailnet SSH after you admit that node's `/32` in `allowed_ssh_cidrs` for the scan only. Pin the key only when both return the identical key blob, record the method in a private receipt, and remove the node's `/32` again.

## DNS

Pick a neutral name on a domain that no cover site uses: a subdomain of a cover-site domain links the origin to that node. Add an `A` record with the `server_ipv4` output and an `AAAA` record with `server_ipv6` where that domain's zone is served: the `managed_dns_records` of the Vultr root for a zone delegated to Vultr DNS, or the [Porkbun root](dns.md) for a zone on Porkbun nameservers. Plan and apply that root. Wait until both records resolve publicly before the first converge; HTTP-01 issuance fails without them.

## Enrollment

Enroll the host through the canonical path: `make wait`, `make install-ssh-recovery`, `make bootstrap-tailnet`, then `make migrate-ssh-ownership`, as in [tailnet-management.md](tailnet-management.md#bootstrap-one-node). The Make targets take the alias as `ANSIBLE_LIMIT=payload-origin-1`; recovery also needs `SSH_RECOVERY_EXCLUSIVE_WINDOW=1`, `SSH_RECOVERY_INVENTORY_SECTION=payload-origin`, `SSH_RECOVERY_INVENTORY` and `SSH_RECOVERY_KNOWN_HOSTS`. Make overrides the controllers' own `SSH_RECOVERY_TARGET`, `SSH_RECOVERY_WINDOW` and `BOOTSTRAP_TARGET` from those variables, so setting the controller names directly on a `make` call leaves them empty and the controller refuses with only a category. The scripts accept the inventory section `payload-origin` only with provider `hetzner`, `env=prod` and `vpn_build_environment` `"prod"`. Keep the hand-written inventory entry in its own ops inventory file, never under `[observability:children]`:

```ini
[payload-origin]
payload-origin-1 ansible_host=203.0.113.30 ansible_port=22 ansible_user=<admin_user output> ansible_ssh_private_key_file=<absolute path of the admin key> provider=hetzner env=prod vpn_build_environment='"prod"'
```

Create the one-node enrollment key with `tag:payload-origin` as its only tag and sign it with `tailscale lock sign`. The Tailnet policy in the ops repository needs a `tagOwners` entry for `tag:payload-origin` and a grant from the operator devices to it on TCP 22; it needs no other grant. After `make bootstrap-tailnet` and before `make migrate-ssh-ownership`, switch `ansible_host` to the Tailnet IPv4 from the handoff and keep the public address in `vpn_host_address`: the migration binds its SSH contexts to both addresses and refuses with `invalid-context-binding` while they are equal. Its contexts file maps the alias to the handoff's `contexts` list. After the migration, restore the placeholder in `allowed_ssh_cidrs` and apply it.

## Converge

```bash
ansible-playbook ansible/playbooks/payload-origin.yml -i <ops inventory> --limit payload-origin-1 -e @<private extra vars> --check --diff
```

The private extra vars file carries `payload_origin_server_name`, `admin_ssh_public_keys` (the full list from the tfvars: baseline rewrites `authorized_keys` from it alone, so a missing operator key locks you out), `allowed_ssh_cidrs` (the placeholder) and `tailnet_management.approved_sources` (the `binding.approved_sources` of the bootstrap handoff). Connect over the Tailnet transport with strict host-key checking against the pinned key, using `vpn_host_address` as the host key alias.

Review the dry run, then run the same command without `--check --diff`. There is no Make target. The first run publishes the port-80 site, issues the certificate with certbot (`--agree-tos` accepts the Let's Encrypt subscriber agreement for the ACME account) and then publishes the HTTPS site. A missing DNS record stops the run before the HTTPS site exists. Renewal runs from the packaged `certbot.timer` and reloads nginx.

## Accept

From the operator machine, with ordinary TLS verification:

```bash
make probe-payload-throttle HOST=<name> UPLOAD=1 NO_STATE=1
```

The verdict must be `ok` with every ladder step completed in both directions. Then confirm from one cloud sentinel node that `curl --disable -sS -o /dev/null -w '%{http_code} %{size_download}' 'https://<name>/__throttle_probe?bytes=131072'` prints `200 131072`.

## Use it

Set `probe_url: https://<name>/__throttle_probe`, `expected_status: 200` and `bulk_bytes: 131072` in each private promotion and liveness configuration, and optionally `watchdog_secrets.reality_probe_bulk_url` to the same URL. Record the URL in the private operator kit, not in Git.

## Recover

The host is disposable. If it fails, destroy and recreate it from the same tfvars, update the DNS records to the new addresses, enroll and converge again; the probe URL does not change. Promotion proofs return `error` or `unknown` while the origin is down, which inhibits rotation rather than causing it.

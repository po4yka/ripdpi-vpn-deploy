# Subscription plane — gap matrix

> **Status:** Current · **Type:** reference · **Tier:** — · **Reviewed:** 2026-11-05

Source: repository-local subscription requirements.

This document compares the documented subscription-delivery architecture against what `roles/subscription-host` actually ships, so the gap is visible and the next iteration has a backlog.

## Architecture target

```
Control plane (Terraform + Ansible + secrets)
  └─ renders scoped per-device payloads
       └─ Delivery host (separate from VPN node)
            ├─ public HTTPS endpoint:
            │    /s/<opaque-token>
            │    /bootstrap/<one-time-token>
            ├─ stores: token hashes, scopes, expiry; encrypted payloads
            └─ does NOT store: REALITY privateKey, provider tokens,
                               deploy SSH keys, master subscription
```

Key principle: a subscription URL is a **bearer secret** (RFC 6750), so it must be issued, scoped, expirable, and revocable. Human-readable or enumerable path segments are forbidden: `vpnd share` must receive an opaque token from `./scripts/issue-sub-token.sh <client> --print-token-only`, not derive a URL from `clients[*].name`.

## Recipient pages

`client_registry.<device>.subscription_origin` records the HTTPS publisher and port for the grant. Issuance and migration store it with the token digest. A refresh must use that publisher. Reissue older grants that lack this field. `vpnd share` uses the recorded origin for every link, including when the selected node is a worker. For sing-box it reads the recorded delivery sources and options, then verifies the profile against the private delivery identity. If the profile has changed, refresh or reissue the grant before sharing it.

`vpnd share` accepts 16 to 64 base64url characters. It checks the full SHA-256 digest against the selected device in `client_registry`. Only a unique, active or delivered grant with a known delivery format can pass. Expired, revoked and prefix-only entries fail. The page offers the app that matches the grant. A sing-box grant produces a local profile and an optional `qr.svg`. A RIPDPI grant produces a RIPDPI import link and an optional `qr-ripdpi.svg`. Use `--qr --type uri` to encode the subscription URL directly or `--qr --type app` for the app import link. Without `--qr`, the page has no QR code and `--type` has no effect.

Use an owner-controlled output directory. For an existing flat bundle, select a fresh directory with `--out`. The command writes the complete bundle into a private generation and then switches the `current` link in one operation. A failed render leaves the active bundle in place. A successful update removes the previous managed generation. Use the printed generation path for `vpn.share_bundles[].local_path`. Finish publication before you generate a replacement. The `/sub/` URL returns profile data. The `/share/` page becomes available only after separate publication.

If the command reports that it activated a bundle but could not confirm durability or cleanup, check `current` before distribution. Keep the private `.publication.json` file and retry with the same output directory. The next run checks the stored directory identities and removes only the inactive generation of that switch. If the identities differ, inspect the directory before you retry.

On the next full rollout, the role retires old token-named page directories. Publish the required pages again with `vpn.share_bundles`. The role copies only `index.html` and the optional `qr.svg` and `qr-ripdpi.svg` files into a directory named with the digest. The page and images contain a bearer URL. Protect these files as secrets. Keep `config.singbox.json` on the operator machine.

Each request for a page or QR image uses the same subscription record and revocation list as `/sub/`. Only a successful check permits an internal nginx redirect to the selected file. The public endpoint sends `Cache-Control: no-store`. Use `make sub-reads ROUTE=share` to inspect authorization results. A successful authorization records zero payload bytes because nginx serves the file.

## Gap matrix

Bootstrap grants use `b1_<10-digit-issued-epoch>_<43-character-random>` with an intrinsic bounded lifetime (default maximum 604800 seconds, `bootstrap_max_lifetime_seconds`); old bootstrap URLs require reissuance. Ordinary `/sub/` URLs keep their existing contract. A persistent maintenance timer (`OnCalendar=*:0/5`, every five minutes) rotates the private read audit and compacts consumed markers only after durably advancing a monotonic retirement fence. Restoring old mirror payloads, increasing the lifetime, or moving the clock backward cannot revive a grant retired by that fence. Admission refuses at the marker capacity instead of deleting fresh replay proof. The compaction cutoff uses the absolute supported 30-day lifetime, independent of current policy and individual short-lived expirations. Mixed-lifetime unexpired proof and earlier valid grants remain intact. Invalid, unknown and already consumed bearer requests do not scan the history.

Fence and lock initialization is limited to a genuinely fresh payload root and absent runtime. Missing authority on a retained tree refuses convergence. Legacy trees and lost authority require separately reviewed retirement/recreation and bootstrap reissuance; deployment must preserve ordinary subscription data. Empty legacy markers are retained conservatively, rather than assigned invented epochs. Defaults and supported bounds are documented in `docs/reference/secrets.md` and the role.

| Property | Target | This repo today | Gap |
|---|---|---|---|
| Per-device opaque token | required | required for `/sub/` and `vpnd share`; generated by `issue-sub-token.sh` | ✓ shipped |
| Token protection | required | Payload and recipient paths use the full token digest. Recipient pages and QR files contain bearer material. | ✓ shipped |
| One-time bootstrap URL | required | `/bootstrap/<token>` via vpn-bootstrap service | ✓ shipped |
| Scoped payload (per-device profile only) | required | per-device with shared server params | ✓ partial |
| HTTPS endpoint with no access log of paths | required | nginx logs only URI-free categories (`status`, `upstream_status`, `limit`) to `vpn-sub.categorical.log`; `error_log` goes to `/dev/null` | ✓ shipped |
| Revocation list | implemented in v1.2 | `subscription.revoked_tokens`; the same run removes the token's `/share/` bundle and refuses to upload one for it | ✓ shipped |
| Rate-limit | implemented in v1.2 | `subscription.rate_limit` + burst, counted per IPv4 address or IPv6 /64; a refused request gets the same 404 as an unmatched path | ✓ shipped |
| Token expiry per device | required | Atomic `<sha256>.document` for new `/sub/` delivery; legacy payload/`.meta` remains readable. vpn-bootstrap returns 410 at expiry for both routes. | ✓ shipped |
| RIPDPI client expiry warning | required | `make issue-sub-token FORMAT=ripdpi EXPIRES=…` normalizes one UTC instant into both the atomic document and `ripdpi.expires`; Android warns before the enforcement point. | ✓ shipped |
| Delivery host separate from VPN node | required | `vpn_subscription_only` inventory var skips every transport role; pairs with multi-operator SOPS split | ✓ shipped (see `docs/how-to/subscription-host-separation.md`) |
| QR bootstrap flow | required | `issue-bootstrap.sh --qr` + `issue-sub-token.sh --qr` writes a PNG | ✓ shipped |
| Payload delivery over pinned SSH | required | `issue-sub-token.sh` and `issue-bootstrap.sh` ignore `~/.ssh/config`, accept only a host key in `INSPECT_KNOWN_HOSTS` (default `~/.ssh/known_hosts`), use the provider's `ssh_port` and forward nothing; `ANSIBLE_SSH_PRIVATE_KEY_FILE` selects the key and `SUBSCRIPTION_SSH_HOST` a management name such as a tailnet address | ✓ shipped |
| Audit log of token reads | recommended | `/var/log/vpn-subscription/reads.log` JSONL; one record per read (consumed/unknown/revoked/expired) with hash prefix + `src_hash` (keyed hash of the source address; the key lives only in the service process) + bytes; pull via `make sub-reads` | ✓ shipped |
| Hashed token storage | recommended | disk paths use `<route>/<sha256(token)>`; plaintext token never on disk | ✓ shipped |
| No `Referer` / no `cache` | required | explicit `Cache-Control: no-store` + `Referrer-Policy: no-referrer` on both `/sub/` and `/bootstrap/` | ✓ shipped |

## Atomic subscription publication

Converge the subscription-host role before new issuance. The issuer requires `subscription-publisher-v1` from the installed service, as `vpn-bootstrap`, before any remote write. A missing publisher, wrong namespace or mirror mode refuses delivery. The publisher accepts one bounded version-1 document with `payload_b64`, `client` and `expires`; it validates JSON without changing the payload bytes. Empty expiry clears the prior deadline.

The service holds the existing private state lock, writes and syncs a private sibling, then replaces `<sha256>.document` and syncs its directory. Readers prefer this complete document. A malformed or unsafe document fails closed; it never exposes a stale legacy payload. Older payload/`.meta` pairs remain a read-only compatibility path when no document exists. Mirror generations copy the complete document with the payload tree. A failed publication reply requires reconciliation of remote delivery and the encrypted registry before retry.

## Client routing lists

With `nginx_xhttp.routing_lists.enabled`, the `vpn-routing-lists` timer downloads `geosite.dat` and `geoip.dat` from operator-configured HTTPS feeds, admits them and publishes them with the operator's INCY profile under `/routing/<token>/` on the node's XHTTP frontend. It adds no listener and uses the frontend's certificate. A client imports `incy://autorouting/onadd/https://<server_name>:<public_port>/routing/<token>/profile.json`. INCY then refreshes the profile itself, and `LastUpdated` changes only when the lists or the profile change.

The feeds move without a pin because self-refresh is the purpose of this path. The lists only reach clients, never Xray on the node. In place of a pin, a candidate must pass a transport digest check, a size cap, a parser and the policy: every referenced tag exists, direct rules contain only bounded domains and networks, `must_direct` names stay direct, `must_not_direct` names and addresses stay out, and direct entry counts stay within `max_change_ratio` of the served generation. Unmatched traffic stays in the tunnel because the role requires `GlobalProxy: "true"`. Any refusal logs a category, exits non-zero and keeps the served generation.

When the profile also enables `vpn.enable_destination_filter`, each run downloads the filter's pinned name and range files, checks their SHA-256 pins and adds to the published profile a block rule for every direct destination that the filter denies: a listed name under a direct domain, a direct domain or exact name under a listed name, and the part of a listed range inside a direct network. Rules go to `BlockSites` and `BlockIp` after the operator's own block rules. The refresher checks both literal rules and feed entries against the canaries. Literal rules for local destinations are exempt from the size limits, because this traffic never reaches the public internet. The exempt names are `localhost`, `local`, `lan` and `internal`. The exempt ranges are subnets of RFC 1918, `100.64.0.0/10`, `127.0.0.0/8`, `169.254.0.0/16`, `224.0.0.0/4`, `::1/128`, `fc00::/7`, `fe80::/10` and `ff00::/8`; they are also left out of the range block list. The same entries in a feed are not exempt. A rule that would cover a name in the filter's `allow_domains` is left out, because a block rule cannot carry an exception. The role requires a `RouteOrder` that starts with `block` when the filter is enabled. Literal site rules must use `domain:` or `full:` even when the filter is disabled. A pin mismatch, an unreachable or invalid deny file or more than 10,000 rules refuses the run and keeps the served generation; the category starts with `block-`. A feed that puts a very broad domain on a direct rule can exceed that limit and stop every refresh until the policy changes.

Feed URLs, rules and canaries are private inputs in `nginx_xhttp.routing_lists`. The token keeps the path undiscoverable; it is not access control.

## What to ship next

1. **Subscription rotation**. Refresh with `./scripts/issue-sub-token.sh <client> --refresh-token-stdin` and pass one token through standard input from a protected source. The command reads delivery options from the encrypted registry. **Refresh keeps the original token and URL valid.** For rotation, set the [device lifecycle](../how-to/device-lifecycle.md) manifest action to `rotate` to issue a replacement grant and retire the old one. Confirm that the new grant works and the publisher rejects the previous token. Use `replace` for a new device credential generation and `revoke` to remove device access across the fleet. Use `make client-drift CLIENT=<device>` to check the delivered profile separately.
2. **`make sub-reads` aggregation** — the read-audit log is JSONL and grep-friendly today; a small summary script (top-pulling tokens, sources per token by `src_hash` within one service run, rate spikes) would help forensics. Compose from `jq` + existing tooling for v1.
3. **Multi-region delivery host** — `vpn_subscription_only` covers the single-host separation case. A multi-region delivery fleet (different ASN, geo-distributed) is the next step; the existing `fleet-rotate` orchestrator can drive it once the inventory pattern is documented.

## What is NOT a gap

These are documented design choices, not gaps:

- No HTML rendering on subscription endpoints.
- No JavaScript on subscription endpoints.
- No browser-style cookies.
- Plain static payload, no API.

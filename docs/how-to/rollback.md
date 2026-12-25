# Runbook — rollback

> **Status:** Current · **Type:** how-to · **Tier:** CORE · **Reviewed:** 2026-11-05

## Purpose and scope

Return a node to a known-good transport state after a change broke it, at the smallest level that fixes the failure: configuration rescue, binary rollback or blue-green replacement.

Three rollback levels. Pick the smallest one that fixes the failure. A deploy that was killed mid-run is not a rollback case: if `make dry-run` reports `interrupted-protected-ingress-transaction` or `interrupted-nginx-publication`, follow the single deploy exception in the [ordinary re-deploy recipe](deploy.md#ordinary-re-deploy-recipe) instead of the levels below.

## Preconditions

- You know which change broke the node (`make verify` output, the watchdog, or a client report) and which level addresses it.
- `ANSIBLE_LIMIT` names exactly one inventory alias; the rollback verbs refuse groups and patterns.
- For level 2, `ROLLBACK_XRAY_VERSION` names a version listed in [the release-line tracker](../reference/xray-release-line.md).
- For level 3, the inputs `scripts/blue-green.sh` reads: `BLUE_ENV`, `GREEN_ENV`, `PROVIDER`, `ANSIBLE_SSH_PRIVATE_KEY_FILE`, a separate `GREEN_SOPS_FILE`, a reviewed `DEVICE_MIGRATION_PLAN`, and the private `GREEN_TAILNET_HANDOFF` and `DEPLOY_SSH_CONTEXTS_FILE` paths it requires before the green node converges. `BLUE_COHORT` (default `device-full`) and `GREEN_COHORT` (default `device-full-tailnet`) must match the cohorts in the migration plan. The green node's enrollment config follows [Bootstrap one node](tailnet-management.md#bootstrap-one-node).

## Authorization

Every target below that uses cloud credentials, inventory, SSH or decrypted secrets needs the operator's authorization for this environment, target and plan before it runs ([decision boundaries](../../AGENTS.md#decision-boundaries)). A reviewable plan or dry-run precedes every mutation. The rollback verbs act on one alias per run; repeat the authorization for each node.

## Level 1 — config rollback (automatic recovery)

The protected transport transaction in `ansible/playbooks/site.yml` validates the staged configuration and commits it only after acceptance. If a stage fails, the play:

1. Restores the accepted ingress and transport generation, when they exist
2. Fails

The restored generation must pass its local checks. If only the request to the external canary (`watchdog_secrets.reality_probe_url`) fails, the restore completes and the output contains `canary-unverified`. The previous generation runs. Check the canary first. If the canary answers from a different place, check the egress of the node. Then run `make verify`.

If the play stops earlier with `canary-unreachable`, the transport did not change and serves users. Earlier roles of the same run, for example baseline packages, can already be complete. The canary answers neither directly from the node nor through the accepted frontends. Wait for the canary or select a different one, then deploy again. A device revocation does not stop here. If the canary is down during a revocation, the transport stays stopped until the canary answers and you resume the same revocation.

You'll see `Protected transport staging failed` in the Ansible output. The rest of the message states if the play attempted the recovery of the accepted generation, and if the firewall was not restored. Run `make verify` to check the services. Its playbook does not compare the configuration with the accepted generation, and its last step, `source-drift`, fails when the refused deploy came from a different revision than the last completed one: the node still records the old revision. Investigate the bad template, fix it, re-deploy.

If the deploy accepted the new Xray configuration but it misbehaves later, trigger the manual rollback on the affected node. It restores only the Xray configuration, not other files such as the nftables ruleset:

```bash
make rollback-config ANSIBLE_LIMIT=<alias>
```

It stages `/etc/xray/config.json.prev`, validates the complete candidate, and commits only after loaded runtime identity and authenticated native forwarding succeed. Refusal restores the exact prior configuration and service state. The previous configuration predates every later device removal, so the rollback is refused (`rollback-readmits-client` or `revocation-rollback-forbidden`) when it would give a removed or revoked device its access back; deploy the current configuration instead.

Both rollback verbs act on exactly one inventory alias per run and refuse a missing limit, a group, a pattern or a list; run them once per affected node.

## Level 2 — binary rollback

Use when a new Xray pinned version misbehaves (slow, leaks, crashes). Previous releases stay in `/opt/xray/releases/<version>-archive/`, or in `/opt/xray/releases/<version>-source-<full-commit>/` for a source build. The paths in the `xray.service` `Environment=XRAY_RUNTIME_BINARY=` and `ExecStart=` lines decide which release runs; `current`, `previous` and `/usr/local/bin/xray` follow them.

```bash
# Find the previous release
ssh deploy@<vps> ls /opt/xray/releases

# Roll the frontend and its private gateways back (one node per run)
make rollback-xray ANSIBLE_LIMIT=<alias> ROLLBACK_XRAY_VERSION=v26.3.27
```

A semantic version selects its exact `<version>-archive` runtime identity. For source builds, supply `<version>-source-<full-commit>` explicitly; archive and source identities are never interchangeable. The corresponding immutable byte receipt and binary digest must match. Bundled assets retain the semantic version identity.

The playbook validates staged configuration with the target binary and assets, then commits selection only after exact loaded executable identity and successful authenticated native forwarding. Refusal restores the complete previous generation. Check mode inspects ownership and predicts changes; it performs no publication, service restart or authenticated probe.

Level 2 moves `xray.service` and every private gateway declared by the validated `/etc/ripdpi/transport-egress/generation.json` together. The runtime transaction is the sole publisher of their release-bound unit files; egress retains process lifecycle ownership. Acceptance proves every main process executes the selected release. A refusal or interrupted transaction restores all original unit inodes and the accepted generation. A later ordinary deploy with the newer pin moves the whole generation forward again.

Existing nodes must converge once to adopt gateway units into the runtime receipt before operator rollback; otherwise rollback refuses with `accepted-gateway-required` before publication. The accepted receipt then retains runtime ownership of those unit inodes. Reverting to the older egress publisher requires a separate complete-generation recovery or node recreation; a source-only revert and ordinary deploy can invalidate the retained ownership claims.

To make the rollback permanent, also update `xray.version` and `xray.linux_*_sha256` in secrets back to the rolled-back version, so future `make deploy` runs don't re-pull the broken release. A production deploy refuses a version outside `xray_runtime_production_versions` (`ansible/roles/xray-runtime/defaults/main.yml`); return an older version to that list only through [the release-line review](../reference/xray-release-line.md).

## Level 3 — blue-green VPS replacement

Use when the host is the problem but still answers on SSH: the address is burned, or you suspect compromise. Step 1 runs `make verify` on blue, and the device migration reads grants from its live publisher, so a dead node (kernel panic loop, hypervisor outage) stops the procedure. For a dead node, use [Path A of the restore runbook](restore.md#path-a--full-rebuild-from-scratch-recommended).

`make blue-green`, `make promote-spare` and `make fleet-rotate` create or use the replacement at the same provider. To leave the provider, use [the procedure below](#replace-a-node-at-another-provider).

> [!CAUTION]
> `make blue-green` creates a billable VPS and later steps destroy resources. It needs live cloud credentials, SSH and decrypted secrets, so it needs operator authorization for the exact environments. Review the green plan and the green dry-run before you type `yes`.

```bash
PROVIDER=upcloud BLUE_ENV=prod GREEN_ENV=green-2026-05 \
  ANSIBLE_SSH_PRIVATE_KEY_FILE=~/.ssh/vpn_deploy \
  GREEN_SOPS_FILE=<private-green-secrets-path> \
  DEVICE_MIGRATION_PLAN=<reviewed-plan-path> \
  GREEN_TAILNET_HANDOFF=<private-handoff-output-path> \
  DEPLOY_SSH_CONTEXTS_FILE=<private-contexts-path> \
  make blue-green
```

For Hetzner, select a distinct first entry in Green's `admin_ssh_public_keys`. If
Blue has only one key and it is the inventory management identity, move the
copied Blue key to the second entry in Green. Keep using the same
`ANSIBLE_SSH_PRIVATE_KEY_FILE` for both nodes. The plan and apply gates check
that the declared key list includes this identity and its first key differs
from the key registered in Blue's state. Each invocation stores its saved plan
in a private temporary directory until apply or exit. When retrying with an
existing Green server, the pinned SSH readiness check verifies access on the
retained server.

`scripts/blue-green.sh` walks eight steps. It waits for a typed `yes` after the green plan, after the green dry-run and before the handover. It also requires the exact device-migration approval digest (typed, or in `DEVICE_MIGRATION_APPROVAL`) and an authenticated host-key pin for green. It stops at the operator pivot so that you move DNS or the floating IP yourself. BLUE_ENV selects the live source node; without it, ENV does. A different explicit ENV beside BLUE_ENV is refused. With `DRY_RUN=1` (or `scripts/blue-green.sh --dry-run`) the script prints its planned sequence and changes nothing.

```mermaid
flowchart LR
  A["1 verify blue"] --> B["2 create green tfvars<br/>only if missing"]
  B --> P["3 green plan"]
  P -->|"typed yes"| C["3 apply green"]
  C --> D["4 ownership + dry-run"]
  D -->|"typed yes"| DE["4 deploy green"]
  DE --> E["5 verify, smoke-test, publish"]
  E --> F["6 operator pivot"]
  F -->|"every device verified"| G["7 drain blue"]
  F -->|"not verified"| H["keep blue and green"]
  G --> I["8 keep green identity"]
```

To work by hand, provision the green environment with the [Terraform procedure](deploy.md#re-deploy-after-a-terraform-change-instance-type-zone-firewall), then complete enrollment and the [ordinary re-deploy recipe](deploy.md#ordinary-re-deploy-recipe) for the green alias, and follow [Device migration](device-migration.md) for the devices. Keep blue for 24-72 hours after the pivot so that cached client connections can fail over. Then retire it:

```bash
PROVIDER=upcloud ENV=prod make destroy
```

> [!WARNING]
> `make destroy` removes the blue server. It lifts `prevent_destroy` by design, through a temporary override file. Run it only after every device has a verified path to green.

If you have a UpCloud floating IP attached to blue, transfer it to green in the UpCloud console (or via API), and the IP-bound clients reconnect without reissuing.

### Replace a node at another provider

No single command moves a node to another provider. Do these steps by hand:

1. Provision the new node at the other provider with [Add a fallback VPS](add-fallback.md#steps). Compare its ASN with the tiers in [the provider notes](../reference/provider-notes.md) before you apply the plan.
2. Give each device a new artifact that contains the new node, with the [device lifecycle](device-lifecycle.md).
3. Keep the old node until each device has connected through the new node. Then retire the old node with `make destroy` for its environment.

## SSH ownership recovery foundation

The separate installer publishes recovery code and persistent systemd units; it does **not** migrate SSH configuration or change listeners, keys, firewall rules or Tailnet policy. From a clean tested checkout, during an exclusive single-node maintenance window:

```bash
make install-ssh-recovery ANSIBLE_LIMIT=<exact-inventory-alias> \
  SSH_RECOVERY_EXCLUSIVE_WINDOW=1 SSH_RECOVERY_INVENTORY_SECTION=vpn
```

The existing generated inventory and pinned known-hosts file are required. `SSH_RECOVERY_INVENTORY_SECTION` is required: use `vpn` for a VPN node or `observability-kuma` for the independent observer. The installer never adds the observer to the persistent VPN inventory. Optional `SSH_RECOVERY_INVENTORY` and `SSH_RECOVERY_KNOWN_HOSTS` select existing owner-controlled files; they never disable host-key checking. Enabled Ansible debug is rejected. Only validated connection fields enter the isolated play.

Installed root operations use `/usr/bin/python3 -I -B /usr/local/lib/vpn-sshd/sshd_bundle.py` with `prepare`, `apply`, `confirm`, `rollback`, `status`, `recover` or `boot-recover`. Mutation requests use bounded JSON on stdin; preserve generation/nonce receipts only in private storage. Preparation requires complete global and direct/Tailnet OpenSSH policy parity and installed recovery readiness. Unconfirmed activation expires and rolls back; boot recovery runs before SSH listeners. Unexpected file drift or corrupt state is an explicit failure that retains evidence for console/rescue recovery.

Do not delete transaction state, install journals or old code generations to clear a refusal. Retry an interrupted installation only with its same generation. Full network rollback, strict post-activation connection promotion and real disconnect/reboot staging acceptance remain separate gates. Until those pass, this foundation is not permission for production ownership migration or a substitute for ordinary desired-state configuration. The baseline template does not set the authentication directives that the bootstrap file owns, so an ordinary deploy keeps the ownership invariant.

## What blocks rollback

- **Lost Terraform state** — without state, Terraform doesn't know about blue. You can `tofu import` to recover, but it's manual. See `incident.md` § "State loss".
- **Lost SOPS secrets** — without secrets, you can't redeploy onto green. Restore from out-of-band backup of the SOPS file or treat as full rotation event.
- **Single shared subscription URL** — if every client uses the same bare-IP URL, switching IPs requires reissuing every URL. Move to per-device subscription tokens (see `subscription-host` role) to make this a non-event.

## When to skip rollback and rotate instead

- If the failure is "REALITY private key suspected leaked" or "operator workstation compromised", rollback is wrong — you need rotation. See `rotate.md`.
- If the failure is "IP got blocklisted by ASN", rollback to a previous config doesn't help. [Replace the node at another provider](#replace-a-node-at-another-provider).

## Verification

`make verify ANSIBLE_LIMIT=<alias>` after every level; for level 2 confirm the running binary version in the verify output; for level 3 confirm the green node serves every profile before the blue one is destroyed.

## Rollback

A rollback that does not restore service is answered by the next level up, or by [rotation](rotate.md) when the cause is a leaked credential rather than a broken change. [What blocks rollback](#what-blocks-rollback) lists the states that need recovery first.

## Evidence to record

The alias, the level used, the version or environment rolled to, the verify result and the reason the change failed, so the forward fix can be planned.

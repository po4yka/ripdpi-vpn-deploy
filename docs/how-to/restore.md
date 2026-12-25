# Runbook — disaster recovery / restore

> **Status:** Current · **Type:** how-to · **Tier:** CORE · **Reviewed:** 2026-11-03

## Purpose and scope

Recover a working node after host loss, either by rebuilding from git plus the encrypted secrets (the designed path) or by restoring the restic snapshot. Recovery time includes access admission, certificate issuance, client handover and authenticated acceptance; no fixed duration is guaranteed. The [verified snapshot](../reference/deployment-status.md#configuration-and-recovery) separates server restore checks from operator-kit and Kuma recovery.

Choose the page for the loss you have:

```mermaid
flowchart LR
    L{What is lost?} -->|age private key| K[age-recovery.md: rebuild the key from Shamir shares]
    L -->|age key, other recipient or YubiKey identity| Y[incident.md: Lost age key, use the other identity]
    K -->|too few shares| I[incident.md: Lost age key, full credential rotation]
    L -->|one UpCloud node, publisher survives| E[executable-recovery.md]
    L -->|node, other scope| A[Path A: rebuild from git and secrets]
    L -->|node, configs needed verbatim from a snapshot| B[Path B: restic snapshot, then Path A convergence]
    L -->|operator kit or Kuma observer| O[Operator-kit and observer recovery]
```

## Preconditions

- The items under [What you need](#what-you-need): the age key or its Shamir shares, the encrypted secrets file, provider credentials and the restic repository access.
- A fresh node meets [the fresh-node prerequisites](#fresh-node-prerequisites) before any deployment step.
- The operator kit catalogue in [the local operator kit](local-operator-kit.md) says where each item lives.

## Authorization

Every target below that uses cloud credentials, inventory, SSH or decrypted secrets needs the operator's authorization for this environment, target and plan before it runs ([decision boundaries](../../AGENTS.md#decision-boundaries)). A reviewable plan or dry-run precedes every mutation. Provisioning a replacement node and deploying to it are separate authorizations; a restore request covers both only when it says so.

## What you need

- The repo (git clone — public).
- The encrypted SOPS secrets file (`~/.config/vpn-provision/prod.secrets.sops.yaml`).
- Your age private key (`~/.config/vpn-provision/age.key`).
- The OpenTofu state for the chosen provider and `ENV` in the encrypted backend (or a bucket version to restore with `make restore-state`) (or willingness to import an existing VPS through `scripts/terraform-env.sh`). `prod` retains Terraform's legacy `default` workspace; other environments use same-named workspaces.
- Optional: a recent restic snapshot from the old VPS, if you want to restore configs verbatim instead of re-rendering from secrets.

## Operator-kit and observer recovery

Recover the independent decryption factor before opening the operator kit. Verify the downloaded archive and its manifest in a private temporary location. Restore the current catalog, source recovery chain, scoped SOPS files and exact Terraform environment state. Do not overwrite active state or apply Terraform as a restore test. Follow [the local kit contract](local-operator-kit.md).

### Restore the operator kit on a new machine

Make sure now, before a loss, that you can get these items without the old machine: the password manager, the login of the backup storage with its second factor, and the age identity or its Shamir shares. The kit cannot supply them. Also record the `origin_sha256` of the kit outside the backup bucket, for example in the password manager. `ACTION=audit`, `ACTION=seal` and `ACTION=backup` print it after the first seal or backup. It stays the same for all later backups, so record it one time.

1. Clone this repository. Install the tools from `mise.toml`. Also install `age` and `age-keygen`, which `mise.toml` does not contain, in the version of `.github/actions/install-sops-age/action.yml` or later.
2. Put the age identity in a private file outside the kit, with mode 0600 in a directory with mode 0700.
3. Download the newest object below `operator-kit/` from the backup bucket. Set its mode to 0600.
4. Restore the kit to a path that does not exist:

```bash
make operator-kit ACTION=restore ARCHIVE="$KIT_ARCHIVE" SHA256="$KIT_ORIGIN_SHA256" IDENTITY="$AGE_IDENTITY" OUTPUT="$NEW_KIT"
```

The command decrypts the archive in memory, checks each file against the manifest, compares `recovery/archive-origin` with `SHA256`, and creates mode-0700 directories and mode-0600 files. It does not use the network and does not overwrite a kit. If it refuses, it prints the reason and leaves no partial kit.

`archive-origin-mismatch` means that the archive does not come from your kit, or that you started a new origin and did not record it. `kit-origin-invalid` means that the archive has no usable origin file, for example because it is older than this check. age encryption does not prove who made an archive: each person who knows the public recipient can make one that decrypts. The origin file is random and exists only in the kit and in its encrypted archives, so another person cannot supply it. If you have no recorded value, decrypt the archive by hand and treat its content as untrusted until you have examined it.

The check does not find an old archive of your own kit. `offsite_operator_kit.verified_at` in the restored `catalog.json` gives the time of the last successful backup before this archive. Compare it with your schedule.

5. Write a new kit configuration for this machine ([fields](fleet-maintenance.md#seal-and-verify-the-operator-kit)) and run `make operator-kit ACTION=audit CONFIG="$KIT_CONFIG"`.
6. Restore the working identities from their own recovery routes. The archive does not contain `runtime/` or working private keys.
7. Verify the selected account and resource before any live use.

Do steps 2 to 5 as a test in a private temporary directory after each change of the age identity or the backup storage. Record the date and the result.

### Restore the observer

A VPN restic restore does not restore the independent Kuma observer. Keep the matching Kuma database and image digest together. Test them in an isolated instance without network or published ports before activation. Provision its age restore credential only for the approved restore window, remove the credential afterwards, and confirm no restore unit remains active. See [observer backup and restore](../reference/observability-operations.md#backup-restore-and-upgrades).

The [scheduled Kuma recovery check](../reference/observability-operations.md#scheduled-download-and-sqlite-recovery) downloads, decrypts and checks the full backup manifest and SQLite database. It does not start the restored application or activate restored data. Keep that result separate from the isolated application test and from the [complete operator-kit readback](fleet-maintenance.md#seal-and-verify-the-operator-kit).

## Fresh-node prerequisites

Both paths require the current [deployment prerequisites](deploy.md#ordinary-re-deploy-recipe). Restore the operator key and encrypted SOPS source first. Select the exact provider, environment, reviewed SSH key and inventory alias. `default` is reserved; use `prod` for legacy production state. Review the existing state and plan before provisioning a replacement. Do not apply over the old node by mistake.

Run each dependent Make goal separately. An inherited parallel Make setting must not start provisioning, inventory generation and deployment at the same time.

```bash
export PROVIDER=upcloud ENV=prod
# Reviewed node key.
export ANSIBLE_SSH_PRIVATE_KEY_FILE="$HOME/.ssh/vpn_deploy"
make init
make plan
# Review the saved plan and obtain authorization for its exact resource changes.
# Set reviewed_plan to the TF_PLAN_APPROVAL value printed by make plan.
make apply TF_PLAN_APPROVAL="$reviewed_plan"
make inventory
# Authenticate the new public host key through the provider console or another
# authenticated channel. Pin it in known_hosts before the first SSH contact.
# ssh-keyscan output alone is not identity proof.
make wait
```

Before the first ordinary `dry-run` or `deploy`, complete these steps for the exact alias. The example paths refer to reviewed private inputs, not generated empty files. Keep JSON inputs at `0600` under an owner-only directory. A fresh node has no accepted Tailnet handoff or socket contexts until bootstrap succeeds.

```bash
deploy_alias='<exact-inventory-alias>'
make install-ssh-recovery ANSIBLE_LIMIT="$deploy_alias" SSH_RECOVERY_EXCLUSIVE_WINDOW=1 SSH_RECOVERY_INVENTORY_SECTION=vpn
# Prepare the one-node private config as documented in tailnet-management.md.
make bootstrap-tailnet ANSIBLE_LIMIT="$deploy_alias" \
  TAILNET_BOOTSTRAP_CONFIG="$HOME/.config/vpn-provision/bootstrap-tailnet.json"
# Use the handoff actually produced by successful bootstrap.
TAILNET_HANDOFFS="$HOME/.config/vpn-provision/tailnet-handoff.json" make inventory
export DEPLOY_SSH_CONTEXTS_FILE="$HOME/.config/vpn-provision/ssh-contexts.json"
# Assemble this exact-alias mapping from observed public and Tailnet sockets.
# Prepare the ownership config with the current source identity and contexts path.
SSH_OWNERSHIP_CONFIG="$HOME/.config/vpn-provision/ssh-ownership.json" make migrate-ssh-ownership
export DEPLOY_PROMOTION_CONFIG_FILE="$HOME/.config/vpn-provision/promotion-configs.json"
export DEPLOY_SSH_BASELINE_FAILURE_RECEIPTS_FILE="$HOME/.config/vpn-provision/ssh-baseline-failure-receipts.json"
unset TAILSCALE_AUTH_KEY
```

Follow [one-node bootstrap](tailnet-management.md#bootstrap-one-node) for its private inputs and output path. Follow [the deployment input table](deploy.md) for both exact-alias mappings. Promotion configuration must bind this node and source; each failure-receipt sink must be distinct and absent. Do not fabricate socket contexts or use empty mappings. Before every retry, review retained failure state and select fresh failure-receipt paths.

## Path A — full rebuild from scratch (recommended)

For one UpCloud replacement with a surviving dedicated publisher, use [executable recovery](executable-recovery.md). It preserves private phase intent, reconciles interrupted provider actions and resumes through device migration acceptance. The manual procedure below covers other admitted recovery scopes.

Rebuild configurations from current secrets and templates. Clone the repository, restore the operator key and encrypted secrets, then complete **Fresh-node prerequisites** above. Use the clean reviewed source revision required by the controller.

```bash
(
set -e
trap 'make clean' EXIT
make decrypt
make validate
review_dir=$(mktemp -d "$HOME/.vpn-review.XXXXXXXX")
make dry-run ANSIBLE_LIMIT="$deploy_alias" ANSIBLE_TAGS= DEPLOY_REVIEW_FILE="$review_dir/runtime"
printf 'Review every change, then type yes to deploy: '
IFS= read -r answer
[ "$answer" = yes ]
IFS= read -r reviewed_runtime < "$review_dir/runtime"
make deploy ANSIBLE_LIMIT="$deploy_alias" ANSIBLE_TAGS= DEPLOY_REVIEW_SHA256="${reviewed_runtime:?}"
make verify ANSIBLE_LIMIT="$deploy_alias"
make source-drift ANSIBLE_LIMIT="$deploy_alias"
)
```

Run `make clean` when abandoning recovery, including after an interrupted shell. Successful convergence is source evidence. Complete the selected authenticated client checks in [deployment acceptance](deploy.md#acceptance-scope-and-completion) before declaring service restored. Existing clients require the correct endpoint; DNS or floating-IP changes are separate authorized actions.

For clients that used a bare IP, regenerate the existing device export with the updated endpoint. Follow the [REALITY rotation procedure](rotate.md) for share links. Use `scripts/new-client.sh` only for a new identity.

## Path B — restore from restic snapshot

Use a trusted recent snapshot only when its rendered server artifacts are needed. The encrypted SOPS source remains authoritative. Complete **Fresh-node prerequisites**, including all three private deployment mappings, before the first tagged deploy. Tag selection does not bypass controller admission.

```bash
(
set -e
trap 'make clean' EXIT
make decrypt
make validate
review_dir=$(mktemp -d "$HOME/.vpn-review.XXXXXXXX")
make dry-run ANSIBLE_LIMIT="$deploy_alias" ANSIBLE_TAGS="baseline,firewall,backup" DEPLOY_REVIEW_FILE="$review_dir/runtime"
printf 'Review the baseline, firewall and backup changes, then type yes to deploy: '
IFS= read -r answer
[ "$answer" = yes ]
IFS= read -r reviewed_runtime < "$review_dir/runtime"
make deploy ANSIBLE_LIMIT="$deploy_alias" ANSIBLE_TAGS="baseline,firewall,backup" DEPLOY_REVIEW_SHA256="${reviewed_runtime:?}"
)
```

Make the approved restic repository available on the replacement node. A local-only repository requires a trusted disk snapshot. A remote repository requires its reviewed credentials and target. Open the pinned exact-node SSH session with the selected operator key. Inspect the snapshot host, tags, timestamp and paths. Copy the full ID of the approved snapshot. Use Bash for this procedure.

```bash
sudo restic -r /var/backups/vpn-restic --password-file /etc/restic/password snapshots --tag vpn-stack --json
printf 'Approved full snapshot ID: '
IFS= read -r snapshot_id
[[ "$snapshot_id" =~ ^[0-9a-f]{64}$ ]] || exit 1
stage=$(sudo mktemp -d /run/vpn-restore-XXXXXXXXXXXX) || exit 1
sudo restic -r /var/backups/vpn-restic --password-file /etc/restic/password \
    restore "$snapshot_id" --target "$stage" --verify \
    --exclude /var/lib/hysteria/acme \
    --exclude /etc/hysteria/config.yaml \
    --exclude /etc/systemd/system/hysteria-server.service || exit 1
```

Native Hysteria ACME requires separate fresh-node admission. Never restore its cache or unit directly into the replacement host. Select a full snapshot ID, restore that exact snapshot into a root-owned mode-0700 directory under `/run/vpn-acme-restore-<8-to-32-alphanumeric-characters>`, and retain that ID. The live `/var/lib/hysteria` parent must be root-owned mode 0750; the cache must be an empty, separate mode-0700 directory owned by the current Hysteria user and group. The Hysteria service must not exist yet.

For the initial full dry-run and deploy, pass a same-owner mode-0600 `ANSIBLE_EXTRA_VARS_FILE` with only `hysteria_acme_restore_root` and `hysteria_acme_restore_snapshot_id`. Use the selected private runtime path and the full 64-character snapshot ID. The role checks the exact production CA, domain, certificate/key pair, metadata and account, then runs its pinned native server and authenticated client in an isolated network. The original ACME configuration uses a disposable cache copy. Only a successful proof permits atomic publication of the normalized cache with current service ownership. An interrupted publication resumes through its retained private journal. An accepted node or a foreign/nonempty cache refuses fresh recovery.

After successful deploy, remove these one-time overrides and the private scratch directory. Ordinary convergence does not copy or change cache contents. A certificate already near its renewal window cannot pass disconnected warm admission; inspect it before choosing fresh online issuance instead. Warm admission proves immediate authenticated service. Only a separate online renewal proves that the CA still accepts the restored account key.

A root restore can overwrite recovery files, SSH policy and deployment source metadata. Keep the restored tree in the private staging directory. Stop if restoration or verification fails. Compare the staged files with the reviewed configuration and promote only individually approved server artifacts. Never copy the tree onto the root filesystem. Preserve SSH, recovery, credential and source authority. Remove the private staging directory after verification. Repeat the bootstrap, ownership and fresh dual-path admission required by **Fresh-node prerequisites**. Retain the observed handoff and refresh the three private mappings. Do not delete a failure receipt to make a retry pass.

After that admission succeeds, use the full **Path A** convergence block to compare and reconcile restored files with current source. Review unexpected drift before deploy, then run scoped authenticated client acceptance. Path B does not make a fresh node ready by copying configuration files alone.

## Configure an existing offsite replica without running backup

Use the dedicated command on an already provisioned node. Full `make deploy`, including a backup tag selection, can converge other roles and start persistent timers; it is not a configuration-only operation.

The production owner must hold an exclusive maintenance window, record the previous timer states, persistently disable and stop both backup timers, and let any active backup or restore finish. Both services and timers must be inactive with no pending jobs. Do not overlap this window with another deploy or a privileged manual backup. The command checks that state but never stops, masks, restarts, or enables units. It requires `UnitFileState=disabled` for both timers so reboot cannot trigger the canonical schedules during recovery. It is not a multi-file power-loss atomicity guarantee. Incomplete persistent recovery bundles also block a new configuration after reboot removes the runtime lock.

The offsite credential must be append-only. Issue one Backblaze key per node, restricted to the private bucket and the prefix `<rclone_path without bucket>/<node hostname>/`, with exactly `listBuckets`, `listFiles`, `readFiles` and `writeFiles`, and keep `hard_delete = false` in its rclone section. Before it writes the rclone configuration, every deploy and this command run `scripts/backup-storage-grant.py` from the controller and stop on any other grant or when the one lifecycle rule covering that prefix keeps hidden versions for fewer than 30 days (`daysFromHidingToDeleting`, with no `daysFromUploadingToHiding`). A compromised node can then only hide objects, and hidden or superseded versions stay recoverable for that window.

Prepare the approved `backup.remote` settings in the canonical encrypted SOPS document and materialize them with `make decrypt`. Keep the existing restic password: configuration compares it privately with `/etc/restic/password`, and never initializes the repository or replaces that password. Before any lock/package/configuration writes, the installed restic also reads the local configuration with `--no-cache --no-lock ... cat config`, explicit repository/password paths, and a 15-second timeout. Output is captured and discarded. This verifies configuration decryption, not integrity or restoration.

```bash
# Clean committed checkout; exact inventory alias, not a group or pattern.
make backup-configure ANSIBLE_LIMIT=node
```

Invoke this as the only Make goal. Its alias and explicitly supplied secret or extra-vars paths are literal data, including `$` and quotes; repository-defined default paths still resolve normally. This is not a sandbox for operator-written Makefiles or `make --eval`.

The controller derives Git cleanliness/provenance under a controlled environment, validates one immutable private inventory snapshot, and invokes Ansible with only that selected alias. SSH uses the selected private key and pinned identity from `~/.ssh/known_hosts`, without SSH config, agents, multiplexing or proxy inheritance. Approved `ansible_host`/`ansible_port` extra-vars change transport while retaining the selected host-key identity. Git routing and Ansible execution/plugin/callback environment overrides are not forwarded; automatic vars plugins are disabled.

**Configuration contract:** tracked AWG role defaults (data only), `all.yml`, `vpn.yml`, selected cohort files in Ansible group order, then SOPS are loaded explicitly; validated extra-vars retain final precedence. External `host_vars` and arbitrary inventory backup overrides are not supported by this intent. The AWG defaults supply the same interface name visible to full-site backup rendering; they do not import or execute AWG tasks or handlers.

The command runs strict secret/certificate and optional extra-vars validation, requires the existing canonical `/var/backups/vpn-restic` repository and units, and converges only the checksum-pinned rclone Debian package rebuilt from the stable source with Go 1.27.3 for the host architecture. This can replace an older or newer rclone package; it does not refresh the package index or request unrelated upgrades. dpkg remains the sole owner of `/usr/bin/rclone`. Package installation still has ordinary dpkg effects; this is not a promise of zero host writes. It stages and validates `/etc/rclone/rclone.conf` and both backup scripts, then replaces them atomically per file in config/backup/drill order. It does not invoke backup, prune, sync, restore, timer handlers, or update the whole-node source manifest.

Any publication or final quiescence-check failure restores all three previous files, including permissions and prior absence. Prior bytes remain in a private `/var/lib/vpn-backup/configure-recovery/<invocation>/` bundle. A stale lock or `rollback-incomplete-keep-timers-stopped` requires owner recovery: **do not resume timers or remove the lock until all three paths have been verified/repaired**. Do not print recovery JSON or copy it into reports; it contains old credentials. Only this invocation's staging is cleaned automatically. An interrupted controller or killed remote process can leave a private lock/bundle for this same recovery.

On success, the owner separately performs the approved initial copy and isolated remote restore before restoring the previous timer states. On an ordinary failed configuration with confirmed rollback, restore those states only after reviewing the reported failure. Configuration success is not offsite-copy or restore proof; the restore runner must actually open the remote repository without fallback. No public destination, shared-key isolation, or provider permissions are invented by this command. Keep reports and Ansible output free of config contents. Enabled `ANSIBLE_DEBUG` is refused; accepted false values are normalized to `ANSIBLE_DEBUG=false` for child processes, including when an inherited Ansible configuration enables debug. Debug logging bypasses Ansible's `no_log` boundary.

## Backup verification (recurring task)

Before the first remote sync, select an empty destination. For a nonempty destination, the remote Restic `config` must match the local repository. If the check fails, verify the destination and repository identity before you retry.

The `backup` role runs a daily snapshot and a weekly non-destructive restore drill. The drill restores the exact latest `vpn-stack` snapshot into private systemd runtime storage, validates the baseline and enabled transport artifacts, removes the restored secrets, and only then updates its success marker. When remote sync is enabled, the drill opens that offsite repository directly and does not fall back to the local copy.

```bash
ssh deploy@<vps>
sudo systemctl list-timers vpn-backup-restore-drill.timer
sudo systemctl start vpn-backup-restore-drill.service
sudo python3 -m json.tool /var/lib/vpn-backup/restore-drill-last-success.json
sudo test ! -e /run/vpn-backup-restore-drill
```

`systemctl start` is the synchronous restore-verification gate and returns nonzero on a missing or stale snapshot, repository/decryption failure, missing artifact, malformed restored Xray JSON, or cleanup failure. Inspect a failure without printing restored file contents:

```bash
sudo systemctl status vpn-backup-restore-drill.service
sudo journalctl -u vpn-backup-restore-drill.service --since today
```

Do not treat an older marker as proof that the latest scheduled run passed; the marker intentionally preserves the last success when a later drill fails.

## Backup repository leak

If you suspect the restic repository itself is compromised (e.g., the remote target was breached, or the password leaked):

1. Treat every secret in the snapshots as compromised — the snapshots contain rendered configs with REALITY private keys, Hysteria certs, AWG private keys.
2. Rotate everything per `rotate.md` levels 2–4.
3. Re-init the repo with a new password (see `rotate.md` § 4).

## RTO / RPO targets

- **RPO** (data loss tolerance): up to 24 hours (daily restic snapshot). Lower if you sync remote more often.
- **RTO** (time to recover): 15–30 minutes for path A on a pre-funded provider account. Add provider-account-creation time if you don't have a sub-account already. This is a planning target, not a measured guarantee for the four-host service; include admission and client acceptance time.

If your operational target is tighter than 30 minutes RTO, you should be running multi-VPS already. See `add-fallback.md`.

## Verification

[Backup verification](#backup-verification-recurring-task) proves only that the latest snapshot restores and its artifacts validate; `make verify`, `make security-verify` and `make smoke-test` complete the acceptance. Compare the observed time with the [RTO and RPO targets](#rto--rpo-targets).

## Rollback

Path A is the fallback for Path B: when a snapshot restore fails or looks inconsistent, rebuild from git plus secrets. A suspected repository leak is handled under [Backup repository leak](#backup-repository-leak) before any restore.

## Evidence to record

Which path was used, the snapshot identity for Path B, the observed restore time, the verify results and any prerequisite that was missing from the operator kit, so the kit catalogue can be corrected.

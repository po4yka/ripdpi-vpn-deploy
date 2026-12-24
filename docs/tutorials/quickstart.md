# Quickstart — provision and deploy the first VPN node

> **Status:** Current · **Type:** tutorial · **Tier:** CORE · **Reviewed:** 2026-11-05

This walks through deploying the full P0+P1+P2 stack to a single UpCloud VPS. All commands run from your operator workstation; you should never SSH the target VPS by hand for routine setup. This tutorial is a single-node learning path, not the four-host service layout in the [deployment snapshot](../reference/deployment-status.md). Console admission, MFA, issuance and acceptance can take longer than the deployment commands.

## 0. Prerequisites

Complete the canonical [first-time workstation setup](../../CONTRIBUTING.md#first-time-setup) before following this deployment guide. It installs the exact pins from `mise.toml`, the hash-pinned Python toolchain, task tools and local hooks, then checks operator prerequisites. Run the Make commands below in the pinned Bash session activated by that setup. In a new shell, restore its explicit tool selection first; a bare `mise exec --` can select different global tool versions.

The commands below also use `age`, `sops`, `xray`, `ssh-keygen` and `shred`; `mise.toml` does not pin them, so install them as the setup guide describes. `shred` is part of GNU coreutils and macOS does not ship it. Deployment additionally needs a domain you control with DNS for nginx-XHTTP and Hysteria TLS, and a public certificate for it (not bundled). The UpCloud CLI `upctl` is optional. Provider credentials and deployment material are configured in the following steps; they are not needed for the credential-free local checks described in the setup guide.

## 1. Provider credentials

UpCloud authenticates via env vars. Use a sub-account, not the master:

```bash
export UPCLOUD_USERNAME='vpn-deploy'
export UPCLOUD_PASSWORD='…'
```

Load these variables from the approved encrypted operator authority for the selected command. Do not store durable plaintext credentials in shell login files or paste them into shell history. They must not appear in `*.tfvars`, Terraform inputs or Git. Protect provider-generated state secrets separately; see [the local operator kit](../how-to/local-operator-kit.md).

## 2. Generate keys

```bash
mkdir -p ~/.config/vpn-provision

# 2a. age keypair (one-time). Losing this key loses every secret: see the warning below.
age-keygen -o ~/.config/vpn-provision/age.key
RECIPIENT=$(grep '^# public key:' ~/.config/vpn-provision/age.key | awk '{print $4}')
echo "age recipient: $RECIPIENT"

# 2b. operator SSH key for the VPS (separate from your daily SSH key)
ssh-keygen -t ed25519 -f ~/.ssh/vpn_deploy -N '' -C 'vpn-deploy operator'
export ANSIBLE_SSH_PRIVATE_KEY_FILE=~/.ssh/vpn_deploy

# 2c. REALITY keypair (one-time per server)
# Use the reviewed, checksum-verified pinned binary in a private terminal.
xray x25519
```

Record the REALITY private key for the secrets file (next step) and the public key for client URIs.

> [!WARNING]
> The age private key is the only way to decrypt `prod.secrets.sops.yaml`. If you lose it, the only recovery is full credential rotation. Back it up now, and split it into Shamir shares as in [step 10](#10-optional--split-the-age-key-for-k-of-n-recovery) and [age key recovery](../how-to/age-recovery.md).

## 3. Fill out the Terraform vars

```bash
cd ~/GitRep/ripdpi-vpn-deploy
cp terraform/providers/upcloud/environments/prod.tfvars.example \
   terraform/providers/upcloud/environments/prod.tfvars
$EDITOR terraform/providers/upcloud/environments/prod.tfvars
```

Required: `server_name`, `zone`, `plan`, `storage_template`, `admin_ssh_public_keys` (a list; put the content of `~/.ssh/vpn_deploy.pub` first), `allowed_ssh_cidrs` (your operator IP, **never** `0.0.0.0/0`). `ssh_port` defaults to `22`; changing it updates cloud-init, the provider firewall, rendered `ansible_port`, wait logic, and the on-host nftables allowlist together. It is a creation-time setting: changing it on an existing node requests replacement and `prevent_destroy` blocks an accidental in-place migration. Use blue-green recreation.

The default full-stack port layout is:

| Profile | Public listener |
|---|---|
| P0 REALITY | TCP/443 |
| P1 nginx-xhttp | TCP/8443 |
| P2 Hysteria2 | UDP/443 |

Keep `nginx_xhttp_public_port` at its default `8443` for single-host full-stack deploys. Direct-only hosts with `vpn.enable_xray_reality: false` may override both the Terraform variable and Ansible `nginx_xhttp_public_port` to `443`.

Find a current Debian 13 / Ubuntu 24.04 template UUID:

```bash
upctl storage list --public --template | grep -E 'Debian 13|Ubuntu 24.04'
```

## 4. Fill out the secrets file

```bash
cp secrets/prod.secrets.example.yaml ~/.config/vpn-provision/prod.secrets.yaml
$EDITOR ~/.config/vpn-provision/prod.secrets.yaml
```

### 4a. Pick a REALITY target

There is no safe default for `xray.target` — see [the six selection criteria](../decisions/0026-terraform-policy-and-secrets-example-decisions.md#a-borrowed-reality-target-meets-six-selection-criteria). Two helpers narrow the search:

```bash
# Discover candidates inside a CIDR or by crawling a public mirror list.
make scan-targets CIDR=198.51.100.0/24
make scan-targets CRAWL=https://launchpad.net/ubuntu/+archivemirrors

# Re-validate any candidate end-to-end. Add NODE_ADDRESS=<node address> to compare its network.
TARGET=mirror.example.com:443 SERVER_NAMES=mirror.example.com \
  ./scripts/validate-reality-target.sh
```

`scan-targets` is a wrapper around [XTLS/RealiTLScanner](https://github.com/XTLS/RealiTLScanner) pinned at v0.2.1 with a sha256 check. It runs **on your workstation, never on the VPS** (the upstream README is explicit that running the scanner in the cloud may flag the VPS). The wrapper drops over-template domains and demotes candidates in the "Avoid" ASN tier (`docs/reference/provider-notes.md`); export `VPS_ASN=<int>` to additionally demote any candidate whose ASN does not match the VPS.

Fill: Xray version + sha256 (from the GitHub release page), REALITY keypair from step 2c, target+server_names (validate with `make validate-target`), nginx_xhttp cert/key (your public CA cert for `vpn.example.com`), Hysteria version + sha256, geodata release URLs + sha256 values, AmneziaWG source tag+commit pins (`amneziawg_go_version` + `amneziawg_go_commit`, `amneziawg_tools_version` + `amneziawg_tools_commit`), AmneziaWG H1–H4 obfuscation params, restic password.

For a P0 host with an owned domain, the optional tactical self-steal mode replaces the external REALITY target with a loopback-only nginx TLS site. Assign the host to the `p0-self-steal` cohort, set `xray.target` to `127.0.0.1:8443`, set the only `xray.server_names` value and `reality_self_steal.server_name` to the same certificate hostname, and provide its public certificate chain and private key in `reality_self_steal.cert_pem` and `reality_self_steal.key_pem`. The role validates SAN, remaining lifetime, key match, listener collisions, and nginx syntax; disabling it removes its files and private listener. It never opens TCP/80 and does not change the public listener contract. DNS publication, production certificate issuance, and the live P0 switch remain explicit operator steps; use [the verified target research](../research/reality-target-selection-2026-07.md) as the promotion checklist.

## 5. Encrypt the secrets file

```bash
sops --encrypt --age "$RECIPIENT" \
  ~/.config/vpn-provision/prod.secrets.yaml \
  > ~/.config/vpn-provision/prod.secrets.sops.yaml

shred -u ~/.config/vpn-provision/prod.secrets.yaml
```

From now on edit only the encrypted file: `sops ~/.config/vpn-provision/prod.secrets.sops.yaml`.

Add the first device only after encryption; `new-client.sh` edits a SOPS file and generates a distinct UUID, shortId, and peer key for that device:

```bash
SOPS_FILE=~/.config/vpn-provision/prod.secrets.sops.yaml \
./scripts/new-client.sh phone
```

The external directory above is the default. Operators who deliberately keep all deployment material next to the checkout may instead use the ignored `secrets/local/config/`, `secrets/local/runtime/`, and `secrets/local/clients/` directories and point `SOPS_FILE` and `SECRETS_FILE` at them from the ignored `.fleet.mk`. Git must never track anything below `secrets/local/`.

## 6. Deploy

This section walks a first node from plan to smoke test. Re-deploys, tag-scoped runs, adding a device and the acceptance checklist live in [the deploy guide](../how-to/deploy.md); do not maintain a second copy here.

Select the private ops checkout and include its `fleet.mk` from the ignored `.fleet.mk` as described in [Operator inputs](../reference/ops-repository.md#input-wiring). Confirm that `TF_BACKEND_ROOT` points to the directory of reviewed backend files. Run the commands in a shell with the state identity and `TF_VAR_state_passphrase` supplied by the operator's encrypted documents. Use the provider identity for the selected node.

Before changing an existing fleet, read [the deployment snapshot](../reference/deployment-status.md). It records the last verified snapshot, named environments, management-path invariant, live validation boundary, and observed operator limitations without publishing endpoints or secrets. It does not establish today's fleet or deployed revision.

```bash
(
  set -e
  trap 'make clean || exit $?' EXIT
  make init
  # must pass before continuing
  make validate
  # configured SECRETS_FILE, mode 0600
  make decrypt
  # pre-deploy REALITY target probe
  make validate-target
  make plan
)
```

Review that plan against the authorized environment, resource identities and cost limits. Stop on unexpected updates or replacement of an existing server. Set `reviewed_plan` to the full `TF_PLAN_APPROVAL` value printed by that plan. Apply only the reviewed plan, then create the staging cleanup manifest when applicable and generate inventory.

```bash
make apply TF_PLAN_APPROVAL="$reviewed_plan"
```

For disposable `ci-staging-*` nodes, create the UUID-bound cleanup manifest from the private exact state immediately after `apply`, before any guest installer or bootstrap write. Follow [the staging sequence](../how-to/ci-real-deploy.md#uuid-bound-operator-staging-cleanup). Use `make inventory` after that manifest step; for a permanent node, generate inventory after the reviewed apply. When recovery behavior is in the agreed acceptance scope, exercise the fixed [controller-loss and reboot recovery verbs](../how-to/tailnet-management.md#disposable-staging-recovery-exercises) with separate one-use enrollment keys after SSH recovery installation and before positive bootstrap. A normal bootstrap interruption is not equivalent. These fault-injection exercises are not prerequisites for every protocol run.

Independently verify the exact node's SSH fingerprint before accepting or replacing its pin, then use `make wait` to check cloud-init. Complete the [exact-node prerequisites](../how-to/deploy.md#re-deploy-after-a-config-or-secrets-edit): install SSH recovery, perform the explicit [Tailnet bootstrap](../how-to/tailnet-management.md#bootstrap-one-node), render inventory again with its confirmed `TAILNET_HANDOFFS`, and perform the documented SSH ownership migration when required. Ordinary deploy cannot enroll a fresh node or migrate its ownership and rejects enrollment keys.

Meet every item in [the deploy preconditions](../how-to/deploy.md#preconditions) before the first `dry-run`. A new secrets file does not contain the dedicated watchdog and transport probe identities. A production node also needs its own site trees and a successful `ci` run on `main` for the checked-out revision.

Prepare the observed `DEPLOY_SSH_CONTEXTS_FILE`, `DEPLOY_PROMOTION_CONFIG_FILE` and fresh `DEPLOY_SSH_BASELINE_FAILURE_RECEIPTS_FILE` sinks for the exact alias. First disposable staging deployment uses the [staging intent](../reference/protocol-liveness.md#first-onboarding-during-a-disposable-staging-deployment); that path is restricted to its staging provider/cohort and does not bootstrap a permanent fleet implicitly. Replace the alias below. Use the same shell for both blocks.

```bash
deploy_alias='<exact-alias>'
review_dir=$(mktemp -d "$HOME/.vpn-review.XXXXXXXX") || exit 1
(
  set -e
  trap 'make clean || exit $?' EXIT
  make decrypt
  # full --check --diff; review changes
  make dry-run ANSIBLE_LIMIT="$deploy_alias" ANSIBLE_TAGS= DEPLOY_REVIEW_FILE="$review_dir/runtime"
)
```

If `dry-run` shows changes you didn't expect, stop and investigate. Don't proceed to `deploy`. Run the following block only after a successful reviewed dry-run and all prerequisites pass. Cleanup runs on exit even after failure; a cleanup failure also leaves the block unsuccessful:

```bash
(
  set -e
  trap 'make clean || exit $?' EXIT
  IFS= read -r reviewed_runtime < "${review_dir:?missing review directory}/runtime"
  make decrypt
  # full real run after review
  make deploy ANSIBLE_LIMIT="$deploy_alias" ANSIBLE_TAGS= DEPLOY_REVIEW_SHA256="${reviewed_runtime:?missing review digest}"
  # post-deploy gates
  make verify ANSIBLE_LIMIT="$deploy_alias"
  # host-hardening checks
  make security-verify ANSIBLE_LIMIT="$deploy_alias"
  # real-traffic test through each profile
  make smoke-test ANSIBLE_LIMIT="$deploy_alias"
)
```

Remove the private review file and its empty directory after use. If any input changes, run a new preview in a fresh directory and review its diff.

Diagnose `dry-run` errors against current source and exact node state. A historical failure does not authorize bypassing a failed prerequisite. The [deployment snapshot](../reference/deployment-status.md#evidence-and-refresh-boundary) keeps current runtime evidence separate from source and local tool failures.

## 7. Generate a client config

For an official sing-box JSON with selector + urltest covering the supported P0 REALITY and P2 Hysteria2 profiles, use the command below. `CLIENT` must be a device that is in the encrypted secrets file and in the last deployment. Step 5 added only `phone`. The examples use `laptop`: enroll it first with the last block of this step, then deploy again.

```bash
(
  set -e -o noclobber
  trap 'make clean || exit $?' EXIT
  # directory 0700, file 0600
  umask 077
  # ignored operator-kit tree
  out=secrets/local/clients/laptop
  mkdir -p "$out"
  make decrypt
  make emit-singbox CLIENT=laptop > "$out/laptop.singbox.json"
)
```

The emitted document holds the device's live credentials. The destination is inside the ignored `secrets/local/` kit, `noclobber` refuses to overwrite an earlier artifact, and the `umask` keeps other local users out; never redirect it into the repository root or a shared folder.

The emitter reads the same private runtime file as `vpnd share`; it does not decrypt again. Do not combine that shared document with per-host `SOPS_FILES`. For independent per-host encrypted inputs, invoke `scripts/emit-singbox.sh` directly without `VPN_SECRETS_FILE`.

The standard artifact intentionally excludes P1 XHTTP because official sing-box does not implement that transport. Use the RIPDPI-specific artifact when one client must receive P0, P1, and P2 together:

```bash
(
  set -e -o noclobber
  umask 077
  mkdir -p secrets/local/clients/laptop
  make emit-bundle CLIENT=laptop > secrets/local/clients/laptop/laptop.ripdpi.json
)
```

The bundle carries the same live credentials as the sing-box document and goes to the same private directory; it reads the encrypted file directly, so no `make decrypt` or `make clean` is needed around it.

Do not import the RIPDPI artifact into a plain sing-box client: it contains both the non-standard `ripdpi` object and an XHTTP outbound.

To enroll a new laptop and write share links, set `SERVER_IPV4` to the verified service address. Use the deployed `COHORT`. If the server defines Xray cohorts, set `XRAY_COHORTS` to the comma-separated names assigned to this device. For an existing identity, use [read-only export](../how-to/rotate.md).

```bash
install -d -m 0700 secrets/local/clients/laptop
OUTPUT=secrets/local/clients/laptop/uris.txt \
SOPS_FILE=~/.config/vpn-provision/prod.secrets.sops.yaml \
COHORT=device-full SERVER_IPV4="${SERVER_IPV4:?Set the verified service address}" \
./scripts/new-client.sh --emit-uri laptop
```

The new private recipient file contains complete links. Standard output contains metadata only. AmneziaWG recovery keys remain in the encrypted registry. Deliver the selected device material through a secure channel. For P1 XHTTP client profiles, use the nginx public port `nginx_xhttp_public_port` (`8443` by default), not the localhost Xray inbound port `nginx_xhttp_port`.

## 8. External health check

```bash
SNI_TARGET=www.cloudflare.com ./scripts/healthcheck.sh

IP=$(PROVIDER=upcloud ENV=prod ./scripts/terraform-env.sh output -raw service_ipv4)
curl -fsS --resolve "vpn.example.com:8443:${IP}" \
  "https://vpn.example.com:8443/"
```

Then connect with the real client and run a real-life traffic test (curl through the tunnel; speedtest if useful).

## 9. Recurring operator-side automation

Keep the complete watcher configuration in the operator checkout's ignored `.fleet.mk` or the private fleet file that it includes. Use absolute paths to the approved files. For example:

```make
TF_BACKEND_ROOT = /absolute/path/to/ops/config/backend
MONITOR_STATE_IDENTITY_SOPS_FILE = /absolute/path/to/state-reader.sops.json
STATE_IDENTITY_SOPS_FILE = /absolute/path/to/state-backup.sops.json
STATE_PASSPHRASE_SOPS_FILE = /absolute/path/to/state-passphrase.sops.json
SOPS_AGE_KEY_FILE = /absolute/path/to/age.key
export AGE_RECIPIENT_FILE = /absolute/path/to/backup-recipients.txt
NTFY_URL = https://alerts.example.com
DOH_URL = https://resolver.example.com/dns-query
REALITY_TARGET_VANTAGE = filtered-cohort-a
```

Set `REALITY_TARGET_VANTAGE` only on the filtered probe host. To enable protocol monitoring, add `LIVENESS_CONFIG` to this same file. Add `WARM_SPARE_ENV` when the warm-spare watcher owns the probe. Configure `PAYLOAD_THROTTLE_HOST` for the payload probe and both `SELF_STEAL_SOPS_FILE` and `SELF_STEAL_DNS_ENV_FILE` for certificate renewal when needed. Initialize the OpenTofu workspace before enabling state jobs. The backup recipients file contains the approved public age recipients.

Preview and install the full configuration together:

```bash
make install-operator-crons DRY_RUN=1 && make install-operator-crons
```

The preview lists the jobs missing from the proposed schedule and compares it with the installed block. For example, removing both identity settings above drops `burn-check`, `asn-drift`, `check-ip-reputation`, `probing-summary` and `backup-state`. Installation stops if an existing job, protocol quorum or configured service URL would be dropped. For an intentional removal, review the preview, then run `make install-operator-crons ALLOW_CRON_REMOVALS=1`. Other crontab entries stay in place.

The reputation and ASN checks send the node address only inside DNS-over-HTTPS queries. Set `DOH_URL` to a resolver you control. Spamhaus can refuse queries from a public resolver. Failed lookups mark the check incomplete. Alerts go to `NTFY_URL`. The jobs read the topic and the optional token from `watchdog_secrets` in `SOPS_FILE` with `SOPS_AGE_KEY_FILE`; neither value enters the crontab. The installer reports when it cannot read the topic, because then no alert can be delivered.

The VPS itself runs a local watchdog every 5 minutes (the `watchdog` Ansible role) that probes the transports and restarts a failed one. It sends no alert until you set `watchdog.provider`, `watchdog.node_alias` and, for ntfy, `watchdog.ntfy_url` and `watchdog_secrets.ntfy_topic`; production refuses the public ntfy service, because it would receive the node address with every alert. The local watchdog covers process, listener, and configuration state only. Configure at least two client-path sentinels per `docs/reference/protocol-liveness.md` before treating liveness as an infrastructure-rotation signal.

Use a technical cohort label for the filtered probe. See `docs/reference/reality-target-monitoring.md` for the two-strike alert and acknowledgement flow.

## 10. Optional — split the age key for k-of-n recovery

```bash
./scripts/age-recovery-split.sh 2 3
```

Distributes 2-of-3 Shamir shares; any 2 shares can reconstruct the age private key. See `docs/how-to/age-recovery.md` for storage discipline.

## What's next

- `docs/how-to/rotate.md` — rotate UUIDs / shortIds / peer keys
- `docs/how-to/rollback.md` — config rollback, binary rollback, blue-green
- `docs/how-to/incident.md` — IP burned / key leaked / panel exposed
- `docs/how-to/restore.md` — restore from restic backup after host loss
- `docs/how-to/add-fallback.md` — add a second VPS in a different ASN

Read `docs/decisions/0001-cdn-not-filtered-path-baseline.md` before you reach for Cloudflare.

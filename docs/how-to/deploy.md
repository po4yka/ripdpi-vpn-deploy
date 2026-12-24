# Runbook — deploy

> **Status:** Current · **Type:** how-to · **Tier:** CORE · **Reviewed:** 2026-11-05

## Purpose and scope

Deploy reviewed runtime changes to exact existing nodes through the canonical dry-run and deployment transaction, add a client device, or re-run after a Terraform change. Fresh nodes are provisioned and enrolled first; this guide starts where [the quickstart](../tutorials/quickstart.md) and [Tailnet bootstrap](tailnet-management.md#bootstrap-one-node) end.

Fresh or recreated nodes need provisioning and first enrollment before deployment; start with `../tutorials/quickstart.md` or the [disposable staging recipe](#staging-first). An already managed node uses the [ordinary re-deploy recipe](#ordinary-re-deploy-recipe).

For report-only host audits, use [security checks](security-checks.md#run-the-host-audit). The `security_audit` role is separate from `site.yml`; ordinary deployment does not run it. Audit collection does not advance the VPN core manifest.

Run commands from the repository root in the pinned Bash session from the [canonical workstation setup](../../CONTRIBUTING.md#first-time-setup).

For the last verified release snapshot, provider-to-role mapping, recorded gate results, and unresolved operator limitations, start with [the deployment snapshot](../reference/deployment-status.md).

## Preconditions

- The pinned Bash session from [the workstation setup](../../CONTRIBUTING.md#first-time-setup), run from the repository root.
- A clean checkout at the revision you intend to deploy; `make source-drift` compares it with the live node afterwards.
- A successful `ci` run on `main` for exactly that revision. Native and Molecule checks run only after merge, so `make deploy`, `make observability-deploy` and blue-green replacement refuse an unverified commit. The check needs an authenticated `gh`. Wait for the main run or check out an earlier verified commit. In an emergency only, set `DEPLOY_UNVERIFIED_SOURCE` to the full commit hash. `staging`, `staging-*` and `ci-*` environments do not need this evidence.
- The node is enrolled: SSH recovery installed, Tailnet bootstrap confirmed, SSH ownership migrated, inventory rendered with its `TAILNET_HANDOFFS`.
- The private deploy inputs exist with mode `0600`: `DEPLOY_SSH_CONTEXTS_FILE`, the promotion mapping and a fresh `DEPLOY_SSH_BASELINE_FAILURE_RECEIPTS_FILE` sink.
- Secrets decrypt inside the guarded subshell printed below; plaintext never outlives the block.
- The watchdog has its own credentials: a dedicated `xray.clients` identity (default name `watchdog`) for REALITY and XHTTP, and a separate `hysteria.clients` identity when Hysteria is enabled. Enroll them before the first deploy; recipient credentials are never used as a fallback, and a failed authenticated probe marks the node unhealthy without restarting a locally healthy service.
- For supplied Hysteria2 certificates, set `hysteria.server_name` to the DNS name the device verifies. Without it the probe uses the ECH inner name, then `nginx_xhttp.server_name`. The masquerade site can have a different name. Native ACME uses the managed domain.
- The transport canary also needs its own probe identities: the Xray client `watchdog` and the Hysteria client `runtime-acceptance-hysteria` (`transport_runtime_probe_clients`). With the watchdog enabled, Hysteria also needs a client named `watchdog` with a password no other client uses. `scripts/bootstrap-secrets.sh` creates none of these three entries; `scripts/ci-bootstrap-secrets.sh` creates the first two only, because staging runs without the watchdog. Add them to `xray.clients` and `hysteria.clients` in the shape of the existing entries, not with `new-client.sh`, which also issues an AmneziaWG peer. Without them the deploy stops at "Admit owned transport probe inputs" or "Validate dedicated Hysteria watchdog identity".
- A production node (inventory `env` or `vpn_build_environment` is `prod`) has its operator-owned site trees (`nginx_xhttp_public_site_dir`, and `reality_self_steal_public_site_dir` when self-steal is enabled) and presents one TLS identity, or records `tls_identity_exception`; see [deploy profiles](../reference/deploy-profiles.md#one-tls-identity-for-each-production-address). The dry run refuses at the same preflight.
- `make deploy-canary` refuses production secrets, including production file names under a canary-named directory: `SECRETS_FILE` must have the basename `vpn-canary.secrets.yaml` and `SOPS_FILE` the basename `canary.secrets.sops.yaml`.
- `SOPS_FILE`, `SECRETS_FILE`, `HOSTS` and `COHORTS` may be set once in the git-ignored `.fleet.mk`, which every `make` call reads; the plaintext runtime path defaults to `${XDG_RUNTIME_DIR:-${TMPDIR:-/tmp}/vpn-provision-$(id -u)}/`.

## Authorization

Every target below that uses cloud credentials, inventory, SSH or decrypted secrets needs the operator's authorization for this environment, target and plan before it runs ([decision boundaries](../../AGENTS.md#decision-boundaries)). A reviewable plan or dry-run precedes every mutation. A request to re-deploy one environment does not authorize another environment or a Terraform replacement of an existing server.

## Acceptance scope and completion

Agree the exact nodes, changed layer, required protocols and resource/cost limits before a live run. Existing authorization covers the named steps and bounded retries and replacement nodes within those limits; obtain a new decision only when the target, policy, cost or destructive scope exceeds the approved bounds. Each attempt still revalidates its current source, exact resource identity, host-key pins and private authority inputs.

- A documentation-only change uses local documentation/contract checks and its selected hosted CI checks; it does not require deploying unchanged runtime merely to advance a source SHA.
- Optional transport activation is separate from code deployment. Bounded XHTTP pools require matching recipient support. Payload failover and TCP reserve selection require the paired client, an explicit policy and two accepted owned HTTPS controls. Record these as disabled or unverified until actual client transfer and failure/recovery pass. Use [the bundle contract](../reference/ripdpi-bundle.md#ripdpipayload_failover).
- An authorized runtime rollout requires the affected local gates and live evidence at the changed layer. Report the tested source revision and deployable digest separately from reused runtime evidence; unchanged digest does not make an old receipt current. Exact source parity remains a separate gate with its existing strict contract.
- Full P0/P1/P2 acceptance requires REALITY, XHTTP, Hysteria2 and AmneziaWG all returning `ok` against their assigned deployed nodes, with authenticated traffic and tunnel DNS; AWG also needs a fresh handshake. An all-four-profile disposable staging result proves that staging target, not the production fleet. Service/listener checks or `throttled` alone do not complete it.
- For a fresh Tailnet-managed node, complete the recovery foundation, positive Tailnet bootstrap, ownership migration and fresh dual-path SSH checks before ordinary deploy. Existing nodes reuse valid installed state; they do not reenroll per run.
- Recovery fault injection, quorum/OTP exercises, physical-device tests, every personal client and backup/restore drills gate a change only when that capability or acceptance scope requires them. State untested environments explicitly.
- If one account, network or runtime is unavailable, keep results from the other available validation lanes and identify the blocked claim. A failed full gate or required live check remains incomplete; another lane does not turn it into a pass.
- Keep per-device credentials private. Finish the applicable rollback and exact resource cleanup, retaining truthful evidence and naming any residual resources or credentials. A failed acceptance can finish cleanup without being called passed.

## Re-deploy after a config or secrets edit

When you've edited a role template, group_vars, or the secrets file, and want to push the change to an existing VPS, prepare the selected node's inputs before using the [ordinary re-deploy recipe](#ordinary-re-deploy-recipe). The file paths in that recipe refer to prepared private files, not files the controller creates for you.

For this existing-node workflow, select and export its reviewed private key before any installer or inventory generation. For staging, use that workflow's key selection below instead; reusable blocks preserve the selected key.

```bash
# Replace with this node's reviewed key.
export ANSIBLE_SSH_PRIVATE_KEY_FILE="$HOME/.ssh/vpn_deploy"
```

| Artifact | Producer | When needed / input or output |
|---|---|---|
| Exact inventory alias, SSH key and reviewed host-key pins | Operator selects the canonical generated inventory entry and verifies its transports | Inputs before recovery, bootstrap or ordinary deploy; an empty `ANSIBLE_LIMIT` selects all `vpn` hosts |
| Disposable staging cleanup manifest | Operator follows [UUID-bound staging cleanup](ci-real-deploy.md#uuid-bound-operator-staging-cleanup) | Input before either installer on disposable staging |
| Installed recovery generation | `make install-ssh-recovery` for the exact alias | Guest output required before bootstrap and ordinary `dry-run` / `deploy`; reinstall only at the documented boundary below |
| Tailnet bootstrap handoff | Successful [one-node bootstrap](tailnet-management.md#bootstrap-one-node) | Private output containing observed contexts; use it to render inventory with `TAILNET_HANDOFFS=<private-handoff-path> make inventory` before ordinary deploy |
| `DEPLOY_SSH_CONTEXTS_FILE` | Operator assembles the exact-alias mapping from observed socket contexts | Private mode-`0600` input before SSH ownership migration, `dry-run` and `deploy`; never fabricate contexts |
| `DEPLOY_PROMOTION_CONFIG_FILE` | Operator prepares the exact-alias mapping using [the promotion schema](../reference/protocol-liveness.md#decision-and-promotion-behavior) | Private mode-`0600` input for `deploy` and for a `dry-run` with `DEPLOY_REVIEW_FILE`; the controller validates copies before SSH and obtains fresh exact-node proof after convergence |
| `DEPLOY_SSH_BASELINE_FAILURE_RECEIPTS_FILE` | Operator maps each exact alias to a distinct, absent absolute sink under a private mode-`0700` directory | Private mode-`0600` input for `deploy` and for a `dry-run` with `DEPLOY_REVIEW_FILE`; the mapping must exist, its receipt sinks must not |
| SSH baseline failure receipt | Deploy controller handles an SSH baseline failure | Private diagnostic output only on that failure; absent after success and never an acceptance receipt. A recovery or cloud promotion refusal reports its fixed `recovery-promotion-*` category, for example `recovery-promotion-payload-input-unavailable` when the client emitter cannot read an input, such as Terraform outputs in a worktree without the initialized workspace; other onboarding failures report `onboarding-refused` |
| Configured `SECRETS_FILE` | `make decrypt` from the selected SOPS source | Private mode-`0600` runtime input before ordinary `dry-run` / `deploy`; remove with `make clean` afterwards |

On a fresh node, or whenever the reviewed recovery generation changes, install the recovery foundation for that one exact inventory alias before the first ordinary `dry-run` or `deploy`:

```bash
make install-ssh-recovery ANSIBLE_LIMIT='<exact-inventory-alias>' \
  SSH_RECOVERY_EXCLUSIVE_WINDOW=1 SSH_RECOVERY_INVENTORY_SECTION=vpn
```

For a fresh Tailnet node, stop after the recovery installer and run the [one-node Tailnet bootstrap](tailnet-management.md#bootstrap-one-node) before `dry-run`. Bootstrap obtains the real management address and socket contexts. The [autonomous recovery exercises](tailnet-management.md#disposable-staging-recovery-exercises) are separate fault-injection tests when recovery behavior is in scope, rather than prerequisites for every disposable acceptance run. When selected, use separate one-use keys before positive bootstrap and retain their evidence. On a fresh Debian node, run the separate policy-preserving SSH ownership migration after bootstrap and before ordinary `dry-run`:

```bash
SSH_OWNERSHIP_CONFIG="$HOME/.config/vpn-provision/ssh-ownership.json" make migrate-ssh-ownership
```

The same target accepts `mode: check` for a read-only preview, then `mode: deploy` for the bounded transaction. The private input file must be mode 0600 and contain exactly `schema_version: 3`, `mode`, `intent`, one `inventory_alias`, `inventory_section` (`vpn` or `observability-kuma`), absolute `inventory_path`, `known_hosts_path`, `contexts_path`, and the current checkout's `source_revision` and `deployable_digest` from `scripts/deploy-source-identity.sh`. The contexts file is the same private per-alias JSON used by ordinary deploy. Migration requires the installed recovery generation and fresh strict SSH/SFTP proof on both public and Tailnet paths before confirmation. It preserves the effective SSH policy; the later baseline transaction applies desired hardening. The explicit observer section does not add that host to the VPN fleet. Old schema-1 and schema-2 inputs are refused; set the intent and refresh the source identity. Use `intent: ownership` for migration. The explicit `observer-dashboard` intent is limited to the observer section and applies the canonical recoverable SSH baseline: local forwarding only to `127.0.0.1:13001`, with no agent or remote forwarding. It uses the same preview, dual-path proof and rollback transaction. Do not manufacture socket contexts to pass deployment readiness. On disposable staging, create the cleanup manifest before either installer. Unset the enrollment key before ordinary `dry-run`/`deploy`, which now reject it.

Run the installer serially in an exclusive maintenance window. Ordinary deployment never installs or repairs this capability implicitly. Before its first site-playbook write, the deploy controller uses the same frozen strict transport to require the exact local bundle generation, root-owned recovery state and lock, a strict `idle`, `committed` or `rolled_back` dispatcher status, and successful installed-unit readiness. Missing, stale, nonterminal or unsafe recovery state fails closed before Ansible. See [rollback.md](rollback.md#ssh-ownership-recovery-foundation) for the installer boundary. A successful source or check-mode preflight is not staging, reboot, disconnect, VPN-path or production acceptance.

If `dry-run` shows changes you didn't expect, **stop**. Investigate. `deploy` refuses a dirty checkout so the live manifest can name an immutable source revision; do not edit or switch the checkout while it runs, because a change during a site run fails the deploy after that node converged. A `dry-run` on a dirty checkout runs the uncommitted files and warns that its source identity names HEAD only. The parity gate compares both that exact revision and the deployable-path digest. A documentation-only commit can leave exact live source parity stale even when runtime bytes are unchanged; report that separately from [documentation acceptance](#acceptance-scope-and-completion). Do not redeploy merely to close documentation work or rewrite manifests by hand. Don't push. The most common cause is a forgotten edit on a different branch, or a role that's accidentally redownloading the binary because the version pin moved.

Both commands freeze the canonical `ansible/inventory/generated.ini` once. An empty `ANSIBLE_LIMIT` selects every `vpn` host. Exact host aliases, canonical cohort groups such as `vpn-p1-web`, and comma unions are accepted. Globs, intersections, exclusions, external pattern files and unknown names are rejected. Every selected host must match `ENV` and any provider specified on the command line or in the environment. For a selection across providers, omit `PROVIDER` and unset it in the environment. `vpnd reconverge` pins the generated inventory and host aliases. With `--host`, it also checks the registered address before SSH. Approved `ANSIBLE_EXTRA_VARS_FILE` inputs still require an explicit limit and apply before readiness.

All selected keys, known-host pins and private inputs are checked before any SSH operation. The default pin file is `~/.ssh/known_hosts`; override it with `INSPECT_KNOWN_HOSTS`. Deployment uses strict host-key checking, no ambient SSH config, proxies, agent or multiplexed sessions. It does not enroll keys or migrate SSH. The separate Terraform `make wait` command retains its first-boot policy. Bootstrap errors and session/deadline failures stop the entire selected deployment without printing raw cloud-init output.

Both `dry-run` and `deploy` require `DEPLOY_SSH_CONTEXTS_FILE`, a same-owner mode-`0600` JSON mapping whose keys exactly equal the selected inventory aliases. Each value contains 2–8 distinct socket-owner contexts captured for that node:

```json
{
  "vpn-p0-node-a": [
    {"user":"deploy","host":"operator-a","addr":"198.51.100.10","laddr":"192.0.2.10","lport":2222},
    {"user":"deploy","host":"operator-a","addr":"100.64.0.10","laddr":"100.64.0.20","lport":2222}
  ]
}
```

Every context must use the effective SSH port, and its `laddr` set must equal the node's literal public and management IP addresses exactly. A missing, hostname-only, duplicated or unrelated management transport refuses locally; the controller never degrades confirmation to the public path alone.

`deploy`, and a `dry-run` with `DEPLOY_REVIEW_FILE`, additionally require `DEPLOY_PROMOTION_CONFIG_FILE`, another same-owner mode-`0600` JSON mapping with the same exact alias set. Each value is the singular schema documented in [../reference/protocol-liveness.md](../reference/protocol-liveness.md#decision-and-promotion-behavior). The controller writes private per-node copies and validates every copy locally before the first readiness or SSH operation; it then runs the exact-node proof only after that node's new SSH configuration is reachable over both public and management transports. A failed proof, stale receipt, or identity mismatch rolls back that node and stops the fleet.

The final input is a same-owner mode-`0600` JSON mapping with the same exact alias set. Each value is a distinct absolute path for a new private failure receipt beneath an owner-controlled mode-`0700` directory. The paths must not exist before deploy, and same-directory filenames must not differ only by case or Unicode normalization. If the controller handles an SSH baseline failure, it creates one mode-`0600` receipt containing only a fixed categorical reason; Ansible remains `no_log` and public output remains generic. A successful deploy leaves the path absent. Never reuse or delete an existing receipt to make a retry pass: configure a fresh path. If the SSH baseline task fails but the expected receipt is absent, treat that transaction outcome as unknown and inspect retained controller/guest state. Receipt absence says nothing about a failure elsewhere in Ansible or deploy. The receipt is diagnostic only and is never protocol or deployment acceptance evidence. A `dry-run` with `DEPLOY_REVIEW_FILE` requires this mapping and checks its paths, but writes no receipt; without `DEPLOY_REVIEW_FILE`, `dry-run` does not read it.

Do not put addresses, identities, probe receipts, or credentials on the command line. The private mapping files are operator inputs and must remain outside the repository. A successful local config preflight is not live VPN evidence.

### Ordinary re-deploy recipe

Use this only after the recovery/bootstrap/ownership prerequisites above are satisfied and all three private mappings have been prepared for exactly the selected alias. Review the promotion inputs and choose fresh failure-receipt sink paths before starting. Replace the example alias and paths with your reviewed inputs; do not create empty mappings to satisfy preflight. Commit the reviewed source change first: `deploy` requires an immutable clean checkout.

```mermaid
flowchart LR
  A["Preflight block: decrypt, validate, dry-run"] -->|"changes as expected"| B["Review every changed line"]
  A -->|"unexpected changes"| X["Stop and investigate"]
  A -->|"interrupted-* refusal"| G{"Recovery<br/>preconditions met?"}
  G -->|"yes"| R["Recovery deploy block"]
  G -->|"no"| O["Escalate to the owner"]
  R --> A
  B --> C["Deploy block: deploy, verify, source-drift"]
  C -->|"pass"| D["Done"]
  C -->|"deploy or verify fails"| E["Rollback guide"]
  A & C -.->|"every exit"| K["make clean"]
```

> [!WARNING]
> Both blocks use live SSH and decrypted secrets. `make decrypt` writes plaintext to `SECRETS_FILE`. Run `make clean` yourself after SIGKILL, power loss or an abandoned run.

Direct `make deploy` requires the digest from a successful dry-run. Use the two blocks below in the same shell for the same alias. The review covers the runtime files, including the liveness configuration, executor binding and manifest. A missing digest or a changed input stops deployment before SSH. For `make deploy-canary`, use `ENV=canary` in the preview and pass its digest to the canary target.

```bash
# Replace with the exact inventory alias.
deploy_alias='vpn-p0-node-a'
: "${ANSIBLE_SSH_PRIVATE_KEY_FILE:?Select and export the reviewed key for this node first}"
export DEPLOY_SSH_CONTEXTS_FILE="$HOME/.config/vpn-provision/ssh-contexts.json"
export DEPLOY_PROMOTION_CONFIG_FILE="$HOME/.config/vpn-provision/promotion-configs.json"
export DEPLOY_SSH_BASELINE_FAILURE_RECEIPTS_FILE="$HOME/.config/vpn-provision/ssh-baseline-failure-receipts.json"
unset TAILSCALE_AUTH_KEY
unset review_file
review_dir=$(mktemp -d "$HOME/.vpn-review.XXXXXXXX") || exit 1
review_file="$review_dir/runtime"

(
  trap 'rc=$?; trap "" INT QUIT TERM HUP; [ "$rc" -eq 0 ] || make clean || :; exit "$rc"' EXIT
  trap 'exit 130' INT
  trap 'exit 143' TERM
  trap 'exit 129' HUP
  trap 'exit 131' QUIT
  set -e
  # writes the configured SECRETS_FILE, mode 0600
  make decrypt
  # gitleaks + lint must pass
  make validate
  make dry-run ANSIBLE_LIMIT="$deploy_alias" ANSIBLE_TAGS= DEPLOY_REVIEW_FILE="${review_file:?missing review path}"
)
```

Continue in the same shell only after the preflight block succeeds and you have reviewed every changed line. Stop and investigate unexpected changes.

```bash
(
  trap 'rc=$?; trap "" INT QUIT TERM HUP; make clean || [ "$rc" -ne 0 ] || rc=1; exit "$rc"' EXIT
  trap 'exit 130' INT
  trap 'exit 143' TERM
  trap 'exit 129' HUP
  trap 'exit 131' QUIT
  set -e
  IFS= read -r reviewed_runtime < "${review_file:?missing review path}"
  make deploy ANSIBLE_LIMIT="$deploy_alias" ANSIBLE_TAGS= DEPLOY_REVIEW_SHA256="${reviewed_runtime:?missing review digest}"
  make verify ANSIBLE_LIMIT="$deploy_alias"
  # Also run by deploy/verify.
  make source-drift ANSIBLE_LIMIT="$deploy_alias"
)
```

Each subshell stops on a failed command and keeps its status. A failed or interrupted preflight runs `make clean` itself; a successful preflight keeps the decrypted file for the deploy block. The deploy block runs `make clean` on every exit, and exits 1 when only `make clean` fails. Do not run the deploy block after a failed preflight. Run `make clean` if you abandon the operation after a successful preflight. SIGKILL and power loss skip the traps; run `make clean` by hand after them. The exported mapping paths are consumed by both controller commands; the reviewed `dry-run` checks all three mappings and does not write failure receipts. Remove the private review file and its empty directory after use. The empty command-line `ANSIBLE_TAGS=` forces the full graph even if the shell or `.fleet.mk` selects tags; preserve it on both commands.

If the exact untagged preview stops with `interrupted-protected-ingress-transaction` or `interrupted-nginx-publication`, it can write a separate `${review_file}.recovery` approval. This approval binds the reviewed inputs to the node, journal type and journal contents. Use a fresh review directory on each attempt. Stop if the file is absent. The controller checks the journal again before the site play and checks source drift for an ordinary nginx publication. Do not combine recovery with a normal digest.

One exception to "do not run the deploy block after a failed preflight": when `make dry-run` stops with `interrupted-protected-ingress-transaction` or `interrupted-nginx-publication`, the node still holds a recovery journal, and dry-run refuses and changes nothing until a deploy recovers it. The first category means a previous deploy was killed (Ctrl-C, lost SSH or the controller timeout) after protected ingress capture and before commit completion, leaving the site journal. A durable `committing` phase means readiness already selected the new generation: recovery finishes its egress commit and retains that ingress. The second means an ordinary nginx publication was interrupted and only its pending journal remains. Before recovering, review every change the refused dry-run reported before the refusal (baseline, package updates, firewall, intrusion prevention, geodata, tailnet management), because the deploy applies them first. Confirm that no other deploy targets the node: the controller's operation locks (see [Preview several nodes at once](#preview-several-nodes-at-once)) cover runs from this operator machine only, and compensation assumes exclusive use. For `interrupted-nginx-publication`, first run `make source-drift ANSIBLE_LIMIT='<exact-alias>'`: it must pass, and the decrypted secrets must be the ones last deployed, because that recovery converges the complete graph from the checked-out source. If it reports drift, check out the revision it names as deployed for this recovery, confirm `make source-drift` passes there, and rerun the full preflight block with a fresh review file at that revision. That revision can recover the journal only if it already contains the pending-journal recovery, which shows as the same `interrupted-nginx-publication` refusal. A revision from before that recovery fails with the older helper's generic refusal instead, and its deploy cannot recover the journal: do not deploy there. Escalate to the owner, who either recovers the journal by hand or approves reviewing the deployable difference between the deployed and current revisions in place of the preview the dry-run cannot give, followed by the recovery from the current revision. When the refusal matches, the changes it reports before the refusal are the pre-block changes this recovery applies: review those, because the refused dry-run you reviewed above came from the newer revision. Then run, with the same exported inputs as the deploy block, for that exact alias. The failed preflight already removed its decrypted file, so this block decrypts again and cleans on every exit:

```bash
(
  trap 'rc=$?; trap "" INT QUIT TERM HUP; make clean || [ "$rc" -ne 0 ] || rc=1; exit "$rc"' EXIT
  trap 'exit 130' INT
  trap 'exit 143' TERM
  trap 'exit 129' HUP
  trap 'exit 131' QUIT
  set -e
  make decrypt
  IFS= read -r recovery < "${review_file:?missing review path}.recovery"
  make deploy ANSIBLE_LIMIT='<exact-alias>' ANSIBLE_TAGS= DEPLOY_RECOVERY_APPROVAL="${recovery:?missing recovery approval}"
)
```

The explicit empty `ANSIBLE_TAGS=` is required: an operator `.fleet.mk` may select tags that skip the protected block, and the recovery lives in that block. This is a mutating run: the ordinary pre-block roles run first. For `interrupted-protected-ingress-transaction`, an undecided journal makes the protected block restore the accepted ingress; when the egress outer route is open it first quiesces candidate transports and afterwards rolls the egress generation back. That run ends non-zero with `interrupted-protected-ingress-transaction` followed by the protected-staging failure message, which is the expected recovery result. A `committing` journal instead completes the retained decision before new staging and then continues the full graph. A failed commit recovery retains the journal and stops before compensation; restore the admitted helper set or diagnose the reported authority refusal before retrying. Resolve a committing journal with this helper before reverting source to an older helper that cannot read it. For `interrupted-nginx-publication` the deploy recovers the recognized pending journal under the nginx unit lock before capturing ingress and then converges the complete graph: protected staging, activation and commit and every later role run in the same deploy, and the refused dry-run could not preview any of them, which is why the source-drift check above comes first. After either recovery, repeat the complete preflight block and deploy block above, from the new revision when there is one. Any other failed dry-run keeps the rule: do not deploy.

Recovery fails closed with the journal retained for manual recovery when the pending journal is unrecognized or foreign, the site journal is malformed, the egress route status cannot be read, the egress helper fails the root-owned ancestry and single-link regular-file admission (`consumer-helper-authority-refused`; the helper is not run in that case), or the egress helper is missing while the route's own durable state (`/var/lib/ripdpi/transport-runtime/outer.json`, or a state directory that is not a root-owned 0700 directory) is present or cannot be judged (`egress-outer-helper-missing`; nothing is adopted or compensated, so restore the complete set of `transport_runtime_*.py` helpers in `/usr/local/libexec/ripdpi-transport-egress` from the deployed revision, each a root-owned regular file with one link, not group- or world-writable, under root-owned directories that are not group- or world-writable, as the next deploy's admission requires, or recreate the node). A missing helper with that state provably absent (no state directory, or a root-owned 0700 one without `outer.json`) is the only missing-helper case that adopts the journal, with the egress route treated as closed. A malformed site journal together with an open egress route is the sharpest case: the rescue quiesces the candidate transports, cannot restore the ingress and stops, so the protected transports stay stopped until manual recovery.

Readiness, convergence and the automatic source-drift check use the same private inventory and transport snapshots. Canonical all/vpn/cohort variables are loaded per host before runtime metadata, secrets and approved overrides; ambient host/group variable files, callbacks and plugin paths are excluded. Ansible also discovers plugins beside playbooks and roles independently of configured paths: custom discovery directories there, symlinked role paths, and `ansible/playbooks/roles` shadow roles are unsupported and rejected before SSH. Keep extensions in a separately reviewed source change rather than these ambient locations. `ANSIBLE_DEBUG` is rejected; normal Ansible check/diff output remains visible. A dirty or changed source after waiting prevents deployment.

Do not waive a failed `dry-run` because an older release had a check-mode limitation. Diagnose the exact current source, toolchain and node state. A successful live deploy does not turn a failed local check into a pass; record the distinction in [the deployment snapshot](../reference/deployment-status.md#evidence-and-refresh-boundary).

### Preview several nodes at once

A full-graph preview takes 17 to 57 minutes per production node, mostly in one round trip per executed task ([the measurements](../research/preview-cost-2026-11.md)). Previews of different nodes can run at the same time; deploys cannot.

The controller takes an exclusive lock for each selected alias in `~/.local/state/vpn-deploy/locks` before it reads the decrypted secrets or contacts a host, in both `dry-run` and `deploy`, and `deploy` also takes one fleet lock. A second run for a held alias refuses with `node-operation-in-progress`, and a second deploy refuses with `deploy-in-progress`, from any worktree of this operator account (the locks follow `HOME`). A preview never takes the fleet lock, so it can run beside a deploy of another node. The locks end with the controller process. They do not cover another operator machine or a CI deploy.

Run each concurrent preview from the same clean worktree at the reviewed revision, one shell per alias, with its own decrypted secrets path, an explicit inventory path that no run writes, and its own log in a private run directory. Pass both paths on the `make` command line: a `.fleet.mk` assignment overrides an exported variable, and the operator kit sets `SECRETS_FILE` there.

```bash
# One shell per alias. Replace the alias and the inventory and mapping paths with the reviewed ones.
deploy_alias='vpn-p0-node-a'
inventory="$HOME/.config/vpn-provision/inventory.ini"
export DEPLOY_SSH_CONTEXTS_FILE="$HOME/.config/vpn-provision/ssh-contexts.json"
run_dir=$(mktemp -d "${TMPDIR:-/tmp}/preview-$deploy_alias.XXXXXX")
secrets="$run_dir/secrets.yaml"
(
  trap 'rc=$?; trap "" INT QUIT TERM HUP; make clean SECRETS_FILE="$secrets" || :; exit "$rc"' EXIT
  trap 'exit 130' INT
  trap 'exit 143' TERM
  trap 'exit 129' HUP
  trap 'exit 131' QUIT
  set -e
  make decrypt SECRETS_FILE="$secrets"
  make dry-run ANSIBLE_LIMIT="$deploy_alias" ANSIBLE_TAGS= SECRETS_FILE="$secrets" ANSIBLE_INVENTORY="$inventory"
) > "$run_dir/preview.log" 2>&1
```

Set `ENV`, `SOPS_FILE` and the key for each alias as the ordinary recipe does. The run directory is private (`mktemp -d` creates it with mode `0700`) because the log holds `--check --diff` output; delete it after the review. Do not copy a node's inventory to `ansible/inventory/generated.ini` for a concurrent preview: another run reads that path. Each controller already keeps its run directory, Ansible home and SSH control sockets private. One management-route stall on the operator machine can stop every concurrent preview at once; rerun the stopped ones. Review each log separately, then deploy one alias at a time with the ordinary recipe. These previews write no review digest, so that recipe runs its own preview. To deploy from a concurrent preview instead, export the promotion and failure-receipt mappings, add `DEPLOY_REVIEW_FILE="$run_dir/runtime"` to its `make dry-run`, and pass the reviewed digest to `make deploy` as `DEPLOY_REVIEW_SHA256` with the same `ENV`, limit, tags and inputs.

### Management route check and slow channels

Before the first SSH command to each node, `make dry-run` and `make deploy` check the management route when the node's transport is a Tailnet address (`100.64.0.0/10` or `fd7a:115c:a1e0::/48`). One warm-up `tailscale ping` waits up to 30 seconds, so that the operator's client connects the node's relay region before the readiness probe; then ten probes measure the route, and the controller prints the route kind and median round-trip time, for example `deploy: management route relayed, median 180 ms`. It prints no address or peer name. The CI deploy, public-address transports and host-name transports are not probed. Why the route is relayed and when it stalls: [management route stalls research](../research/management-route-stalls-2026-11.md).

| Refusal | Cause | What to do |
|---|---|---|
| `management-route-unreachable` | The warm-up probe got no reply in 30 seconds: the node is offline in the Tailnet, the route is down, or the local Tailscale client is stopped or logged out | Check `tailscale status` on the operator machine and that the node is online, then run the block again |
| `management-route-lossy` | At least one of the ten probes got no reply | Fix the operator network or wait, then run the deploy block again |
| `management-route-slow` | Median round-trip time above 400 ms | Use a network with a direct or nearer relayed route, or a remote executor |
| `management-route-unmeasured` | The `tailscale` CLI is missing from `PATH`, failed or printed no reply | Put the `tailscale` CLI on `PATH` and confirm that the node is online |

The refusal comes before any change to that node, so it needs no recovery: run the same deploy block again when the route is healthy. In a multi-node deploy, nodes earlier in the run may already have converged. The gate measures the route once; a later stall is covered by the session settings. The shared SSH master that Ansible tasks use, in both modes, sends keepalives every 15 seconds and survives 300 seconds of silence (a change of the operator's home relay region has cost up to about 117 seconds of replies), retries only its initial connection, and Ansible waits 92 seconds for the sudo prompt. Ansible SSH retries stay off, because a retry after a lost connection can run a protected-transaction task twice.

### Coverage silence during the transport restart

A deploy restarts the node's transports for about one minute. The node heartbeat refuses while a declared service is down, so without a silence `ObservabilityExternalCoverageUnavailable` fires as `critical` for the node. To prevent this false alert, set all three of these values in the environment or in `.fleet.mk`:

| Setting | Value |
|---|---|
| `DEPLOY_SILENCE_OWNER` | Gateway owner slug that already exists in `observability_secrets.silence_gateway` |
| `DEPLOY_SILENCE_COLLECTOR` | Exact inventory alias of the collector host |
| `DEPLOY_SILENCE_ENVIRONMENT` | The gateway's `environment` label, the same value the alerts carry |

`DEPLOY_SILENCE_INVENTORY` selects the inventory that contains the collector; the default is `ansible/inventory/generated.ini`. `DEPLOY_KNOWN_HOSTS` gives the host key pins; under `make deploy` the Makefile sets it from `INSPECT_KNOWN_HOSTS`, so set that variable there. `make deploy` and the `rotate-credentials` step of `make device-lifecycle` then silence only the coverage alert of each node with an `observability_node_id`: before that node's mutating playbook starts, they create a silence that matches `environment`, `node` and `component=observability-external-coverage` for about two hours (the site timeout plus a short margin). After success they create a five-minute tail silence and delete the main one; after a failure or interruption they delete the main one at once, so a broken transport still alerts. `make dry-run`, `verify` and check runs never create a silence.

A silence failure prints `deploy: warning: maintenance silence <category>` and the deploy continues; the worst case is the old false alert. If the controller dies, the silence stays only until its finite end. A node that the collector's topology does not list is not silenced and prints a warning. A deploy of the collector node itself also silences the fleet `pipeline` and `delivery` coverage alerts for its window, because they carry the collector's node id. With none of the three settings the deploy behaves as before. `device-lifecycle` does not read `.fleet.mk`; export the settings in its shell.

### Managed public TLS during DNS cutover

The ordinary full deployment prepares the real nginx HTTP-01 vhost, then waits up to 600 seconds for public DNS before it requests a certificate. Keep that deployment running. Do not start another deployment or publisher for the host.

From an independent cloud host, request the new public address with the intended HTTP Host header. Require the prepared vhost's HTTP 301 and exact canonical HTTPS Location on each allocated address family. This proves basic HTTP readiness, not a trusted certificate. Only then apply the separately reviewed DNS plan and verify its outcome. Do not write a synthetic challenge or start a second HTTP server.

The wait requires three consecutive matching samples from two public resolver views. Each certificate name must resolve to exactly the Terraform-owned IPv4 and optional IPv6 from canonical inventory; an old or extra AAAA refuses. An auxiliary certificate name can be a CNAME to the canonical name. External aliases and longer chains refuse. DNSSEC metadata does not add address authority. Check mode makes no DNS or CA request.

Timeout, DNS child interruption or CA failure uses normal protected ingress/firewall compensation. Controller cancellation or loss can retain the owned journal because the Ansible process cannot complete rescue. Recover it through the ordinary full-deploy procedure for an interrupted transaction; do not assume that HTTP or firewall state was restored after cancellation. DNS is a separate Terraform operation and can remain changed after host compensation. Preserve that outcome and use the ordinary full deployment to retry; do not delete the journal or bypass admission. Successful HTTPS, automatic renewal and authenticated protocol traffic still need their separate acceptance checks.

## Re-deploy after a Terraform change (instance type, zone, firewall)

Select the private ops checkout and include its `fleet.mk` from the ignored `.fleet.mk` as described in [Operator inputs](../reference/ops-repository.md#input-wiring). Confirm that `TF_BACKEND_ROOT` points to the directory of reviewed backend files. Run the commands in a shell with the state identity and `TF_VAR_state_passphrase` supplied by the operator's encrypted documents. Use the provider identity for the selected node.

> [!CAUTION]
> `make apply` changes real provider resources and can bill. Stop at any destroy or replace in the plan.

After review, set `reviewed_plan` to the exact `TF_PLAN_APPROVAL` value that `make plan` printed. It includes the provider, environment and SHA-256 of the private copy that passed policy. Apply refuses a missing value, another target or changed bytes. Review a new plan if a check fails. For a private automation run, set `TF_PLAN_FILE` to an absolute plan path and `TF_PLAN_APPROVAL_FILE` to an unused path in a private directory with mode `0700`. Keep the approved value separate from the plan until apply.

`vpnd deploy` uses a private plan and asks for two separate reviews. The first permits the infrastructure change. After inventory and readiness checks, the second permits the runtime change shown by the dry-run. Both `vpnd deploy` and `vpnd reconverge` compare the selected inventory, source, private inputs, SSH context, promotion settings, sites and tags with the dry-run before convergence. A declined runtime review leaves any completed infrastructure change in place.

```bash
: "${ANSIBLE_SSH_PRIVATE_KEY_FILE:?Select and export the reviewed key for this node first}"
# initialize/select the chosen PROVIDER + ENV workspace
make init
# READ THE PLAN
make plan
# If it shows "destroy and recreate" on the server, STOP — that's
# infrastructure rollback, not config rollback. See rollback.md
# § "Level 3 — blue-green VPS replacement".
# only if the plan was non-destructive
make apply TF_PLAN_APPROVAL="$reviewed_plan"
make inventory
# cloud-init must finish before either guest installer
make wait
# Re-establish the current recovery/bootstrap prerequisites above if the node
# or inventory changed; do not copy management overrides from an old snapshot.
# Continue with the ordinary re-deploy recipe above, including its private inputs.
```

> [!WARNING]
> `make destroy` is irreversible. `prevent_destroy = true` on `upcloud_server` blocks accidental destruction in `tofu apply`; `make destroy` lifts it on purpose through a temporary override file so the tracked source stays clean.

## Replace a server with existing devices

Follow [Device migration](device-migration.md) before retiring the source. Blue-green requires a separate `GREEN_SOPS_FILE` and a reviewed `DEVICE_MIGRATION_PLAN`. It prepares device identities before target convergence, preserves every active subscription URL, and gates drain on fresh device path evidence. Keep the source available while any device is only published or received. Publication, device receipt and successful target traffic are separate states; a healthy replacement alone does not complete device migration.

## Admit a new node address into RIPDPI bundles

A RIPDPI bundle names a node address only after a filtered-side vantage reached it. The gate runs in every RIPDPI bundle path: `make emit-bundle`, device issuance, device migration and subscription token delivery. The read-only drift check is exempt.

1. From a device in the filtered network, run the RIPDPI diagnostics address check against the node listener. It completes a TCP connect and a TLS handshake, then moves an exact body of at least 64 KiB in each direction on the same connection, and signs the result as one attestation in the [node address check contract](../../contract/node-address-check.schema.json). A completed handshake alone is not evidence: a post-handshake cut lets the handshake and the first TLS record (about 16 KiB) through and then drops the flow without a reset. Version 1 attestations, which carry no bulk result, are malformed under version 2 and refuse every admission; replace them with fresh version 2 checks.
2. Copy the attestation JSON file into the private directory named by `ADDRESS_ATTESTATION_DIR`, for example under `secrets/local/`. List the public key of each trusted vantage device, one base64 key per line, in the file named by `ADDRESS_VANTAGE_KEYS`.
3. Record the ASN of the address: `scripts/probe-asn.sh <node-address> >> "$ADDRESS_ASN_FILE"`. The lookup runs once on the operator machine; the gate reads only this private file, so admission itself makes no network lookup. The newest line for an address counts.
4. Check the address before you emit or issue: `python3 scripts/address_admission.py <node-address>`. It prints the hoster-tier warning of an admitted address on stderr. Bundle paths do not print it, because delivery treats stderr output as a failure.

Only the newest attestation of each vantage key for each address counts. The gate admits the address when one trusted attestation for that exact address, not older than seven days, reports TCP pass, TLS pass and bulk pass, and no two vantage keys failed the /24 block of the node. Otherwise it refuses and no bundle contains the address:

| Message | Cause | Action |
|---|---|---|
| `set ADDRESS_ATTESTATION_DIR and ADDRESS_VANTAGE_KEYS` | No vantage configuration | Configure both paths |
| `no fresh filtered-side TCP, TLS and bulk result` | No attestation, a stale one, one with only an ICMP result, or one whose bulk stage did not run | Run the address check |
| `one filtered-side vantage failed a node address` | One vantage key reported a TCP or TLS failure | Recheck from a second independent device, or recreate the node |
| `two independent filtered-side vantages failed the /24 block of a node` | Two vantage keys failed addresses in the same /24 | Recreate the node with a new address |
| `an attestation is malformed, unsigned, from the future or from an untrusted vantage` | Bad input in the evidence directory, including any file from a vantage key that was removed from the trust file | Remove or replace the file |
| `set ADDRESS_ASN_FILE` | No readable ASN record file | Create the file with step 3 |
| `hoster-asn-tiers.json is unreadable or malformed` | The tier file in the checkout is broken | Restore it from Git |
| `no ASN record for a node address` | The file has no line for the address, or its newest line has no ASN | Run step 3 again |
| `AS<n> (<family>) is in the Avoid tier` | The ASN is in the Avoid tier of [the hoster ASN tiers](../../contract/hoster-asn-tiers.json) | Recreate the node on another hoster family. To keep it, list the ASN in `ADDRESS_AVOID_ASN_ACK` (space- or comma-separated, with or without the `AS` prefix); the CLI then prints a warning for it |

The hoster tier is checked after the vantage evidence. An ASN in the unmeasured tier, or one that the tier file does not list, is admitted with a warning: it is usable, not claimed safe.

ICMP is never evidence. An attestation records the ICMP echo result as a hint only: no reply with a TLS pass admits, and a reply with a TLS failure refuses. A reissued bundle is a new admission, so an existing node also needs an attestation not older than seven days.

## Add a new client device

Set `SERVER_IPV4` to the verified service IPv4 address and select the deployed `COHORT`. If the server defines REALITY cohorts, set `XRAY_COHORTS` to the comma-separated names approved for this device. For an existing device, use [read-only export](rotate.md).

```bash
install -d -m 0700 secrets/local/clients/laptop
OUTPUT=secrets/local/clients/laptop/uris.txt \
SOPS_FILE=~/.config/vpn-provision/prod.secrets.sops.yaml \
COHORT=device-full SERVER_IPV4="${SERVER_IPV4:?Set the verified service address}" \
./scripts/new-client.sh --emit-uri laptop

(
  e=prod
  trap 'rc=$?; trap "" INT QUIT TERM HUP; make clean ENV="$e" || [ "$rc" -ne 0 ] || rc=1; exit "$rc"' EXIT
  trap 'exit 130' INT
  trap 'exit 143' TERM
  trap 'exit 129' HUP
  trap 'exit 131' QUIT
  make decrypt ENV="$e" || { rc=$?; echo "decrypt failed; nothing rotated" >&2; exit "$rc"; }
  # every node of the environment
  for node in <alias-1> <alias-2>; do
    make rotate-credentials ENV="$e" ANSIBLE_LIMIT="$node" &&
      make verify ENV="$e" ANSIBLE_LIMIT="$node" ||
      { rc=$?; echo "stopped at $node" >&2; exit "$rc"; }
  done
)
```

`rotate-credentials` re-renders the credentials of the enabled transports (Xray, Hysteria, AmneziaWG, Snell and Naive) and the subscription revocations, and acts on exactly one inventory alias per run, so run the rotate and verify pair with the same alias for every node of the environment; the new device works on every node, and any client removed from the secrets is revoked, only after all nodes are rotated and verified. A failed decrypt must not reach the loop: a plaintext file left by an earlier session would be deployed instead of your edit, so the loop runs only after a successful decrypt. The sequence runs in a subshell that names the environment once (`e=prod`) and installs the `make clean` cleanup before it decrypts. It turns an interrupt, a quit, a termination or a hangup into an exit and the cleanup ignores a second one while it runs, so the decrypted file is shredded on every exit path the shell can catch. The subshell exits with the status of the failing step, or 1 when only `make clean` fails. After SIGKILL or a power loss, or whenever `make clean` reports a failure, run `make clean` yourself with the same `ENV`. When adapting the block for another environment, change both the `SOPS_FILE` path of the `new-client.sh` step and `e=`. The refusal conditions and the limits of the cleanup are in [rotate.md](rotate.md#1-single-client-leak).

Hand the AmneziaWG private key (printed by the script) to the device through a secure channel. Wipe it from your terminal scrollback.

## Selective deploy with tags

The controller forwards `ANSIBLE_TAGS` to both `dry-run` and `deploy`, so a tagged dry-run reviews the same roles that the tagged deploy applies. Give both commands the same value. Use the [ordinary full re-deploy recipe](#ordinary-re-deploy-recipe) for the reviewed full workflow, and keep its explicit empty `ANSIBLE_TAGS=` overrides. The role tags remain defined in `ansible/playbooks/site.yml`; baseline and firewall carry `always` tags and also run during a tagged deploy.

Initial firewall convergence retains the accepted AWG peer policy. New AWG policy is accepted by the complete AWG runtime transaction after protected transports commit. A tagged run that omits protected consumers refuses a changed protected listener contract before publishing it. Use the ordinary full re-deploy recipe when transport ports or enabled transports change.

## Staging first

### Use an independent cloud sentinel

For a fresh deployment with no local VPN probe, use `cloud-promotion-intent` in the exact-alias `DEPLOY_PROMOTION_CONFIG_FILE` mapping. `make deploy` freezes the intent before runtime writes and installs the standard native SSH sentinel after transport convergence. The policy must require exactly the transports enabled by the selected cohort. Full staging requires all four profiles; the separate P0, P1 and P2 nodes require their own subsets.

A permanent cloud node becomes that sentinel by enabling the `liveness-sentinel` role (`vpn.enable_liveness_sentinel`, research tier, allowlisted per host): it installs the pinned probe engines into a role-owned prefix and publishes the `expected_runtime` pins to copy into the liveness configuration. See [Prepare a cloud sentinel's runtime](../reference/protocol-liveness.md#prepare-a-cloud-sentinels-runtime-with-the-liveness-sentinel-role). The long-lived split-hop Node B (`vpn-split-hop-egress-live`) enables it for its Node A.

The schema-1 intent has `kind`, `target_identity`, `host`, `cohort`, `client`, `liveness` and `inputs`, plus `schema_version`. Use the normal liveness document without `applied_at`; the controller creates that epoch. `inputs` contains `provisioning_manifest`, `sops_file`, `age_key_file` and `awg_key_file`. The AWG path is required only for an enabled AWG profile; otherwise use JSON `null`.

Prepare one private schema-1 provisioning manifest with these fields:

| Field | Required content |
|---|---|
| `source_revision` | Exact clean source commit |
| `target`, `sentinel` | Each has `provider`, `environment`, `inventory_alias`, immutable `server_id` and SHA256 of the bytes that `PROVIDER=<provider> ENV=<environment> scripts/terraform-env.sh state pull` returns now, in `state_sha256` |
| `state_directory` | Existing empty mode-0700 output directory for this target |
| `sops_file`, `age_key_file` | The same authoritative files as the intent |
| `cleanup_manifest` | Original registered UpCloud cleanup authority for a `ci-staging-*` target; JSON `null` for a permanent target |
| `sentinel_known_hosts`, `sentinel_identity` | Independently verified host-pin file and the operator SSH identity |

The controller reads the state of each provider and environment through `scripts/terraform-env.sh state pull` and keeps it in memory; the state identity and `TF_VAR_state_passphrase` must be in its environment. It requires state version 4, one active server and no tainted or deposed server. Target and sentinel must have different resource identities, aliases and public IPv4 addresses. The sentinel must be a permanent cloud node from an admitted provider, with pinned runtimes installed through its trusted preparation flow. Provider inventory and price checks remain required before provisioning.

Use an explicit SSH alias for the sentinel. Its liveness record must set `vantage: external`, the state-derived public IPv4 in `ssh_transport_host`, and that address as `ssh_host_key_alias` (use `[address]:port` for a non-22 port). When public SSH to the sentinel does not admit the operator's current address, set `ssh_transport_host` to the sentinel's Tailnet address and `ssh_host_key_alias` to its inventory alias instead. The pin file must then list that alias and the state-derived public address on the same key, as in `node-a,<public-address> ssh-ed25519 <key>`; the controller refuses a Tailnet route whose alias key differs from the public-address key, and any other non-public transport. The probes still run from the sentinel's public address, so the vantage stays external. Configure one `IdentityFile`, `IdentitiesOnly yes`, `IdentityAgent none`, the declared `UserKnownHostsFile`, and `GlobalKnownHostsFile /dev/null` for the alias. Native probe commands disable external known-host commands. The controller compares resolved SSH settings and probes the original key, hostname and fresh cloud-init marker before installation and before proof publication. `IdentityFile` accumulates across matching blocks, so exclude the alias from every `Host *` block that adds one (for example `Host * !<sentinel-alias>`); check the result with `ssh -G <sentinel-alias>`.

In `DEPLOY_PROMOTION_CONFIG_FILE`, the value for the target alias is the intent object itself, not a path to `intent.json`; a path fails with `promotion proof configs do not match selection`. After that first deploy, use the published `promotion-proof.json` object as the alias value for later deploys. Every later source change alters the deployable digest that the proof binds. Before the next deploy, set the new digest from `scripts/deploy-source-identity.sh --digest` in both the proof's `target_identity.deployable_digest` and the sentinel `target.deployable_digest` of the liveness configuration that the proof names. Otherwise the deploy stops with `promotion proof configs do not bind selected targets`, or with `local command failed` from `sshd-promotion-proof.py --validate-config`. The controller proves liveness again after convergence.

The provisioning manifest is a private capability, not provider or VPN success evidence. Keep the real reviewed state and pin acquisition record. The normal fresh protocol evaluator must still pass before and after SSH policy activation. An installed runner or an issued epoch does not satisfy that gate.

### Use the disposable operator executor

This disposable recipe uses **UpCloud only**: the linked UUID-bound cleanup instructions describe its exact resource set and initial manifest inputs. Read the [provider credentials and inputs](../../terraform/providers/upcloud/README.md), the [staging tfvars example](../../terraform/providers/upcloud/environments/staging.tfvars.example) and the [cleanup prerequisites](ci-real-deploy.md#uuid-bound-operator-staging-cleanup) before planning. Record the run's owner, maximum concurrent VPS/executors, reviewed provider plan/storage, monetary ceiling, retry count and cleanup deadline before creation. Stop at the first owner limit and allow time for guarded cleanup before capability expiry; expiry does not cancel provider billing. Prepare private `terraform/providers/upcloud/environments/<ENV>.tfvars` for the selected environment, with the reviewed SSH public key and narrow allowlist. Its `server_name` must match the exact hostname used by cleanup. Explicitly set `enable_backups=false`, `additional_public_ip=false` and initial `enable_provider_firewall=false`; the cleanup contract rejects resources outside its owned set. Provider credentials stay in environment variables, never tfvars.

Export the selections in the shell used for all commands below. Replace the technical suffix and private-key path before running Make:

```bash
export PROVIDER='upcloud'
# Replace the technical suffix.
export ENV='ci-staging-<technical-id>'
# Reviewed key for this node.
export ANSIBLE_SSH_PRIVATE_KEY_FILE="$HOME/.ssh/vpn_deploy_staging"
```

Keep this environment selected for the node lifetime; the cleanup and recovery guards require the `ci-staging-` prefix. An unexported shell assignment does not reach Make, which otherwise defaults to production. Then:

1. Follow the [Terraform change procedure](#re-deploy-after-a-terraform-change-instance-type-zone-firewall) from `make init` to create/select the new staging workspace, then only through the reviewed `plan` and `apply` steps, one command at a time. Keep the staging key exported above; its reusable steps preserve that selection. Stop on unexpected replacements or drift; do not continue to its inventory, recovery/bootstrap or deployment steps yet.
2. For disposable staging, create the [UUID-bound cleanup manifest](ci-real-deploy.md#uuid-bound-operator-staging-cleanup) immediately after apply and before either guest installer.
3. Resume inventory generation and `wait`, then complete the recovery/bootstrap/ownership prerequisites above for the exact staging node. Prepare the staging alias, dedicated secrets and all three private mappings. `scripts/ci-bootstrap-secrets.sh` generates the dedicated secrets with a separate Hysteria acceptance probe; `device-full-staging` enables geodata, so pass the pinned release URLs and digests through its `GEODATA_*` inputs. For the first data-plane deployment, use the supported [disposable staging intent](../reference/protocol-liveness.md#first-onboarding-during-a-disposable-staging-deployment) in the promotion mapping; prepare its executor with `make prepare-disposable-liveness`, then install its sentinel runtimes with `make provision-disposable-liveness-runtime` and use the printed `expected_runtime`. It produces the sentinel binding and promotion config during `make deploy`. Then use the [ordinary recipe's](#ordinary-re-deploy-recipe) preflight and deploy blocks. For subsequent deploys, prepare promotion inputs for the current target/source identity from the produced config and use fresh failure-receipt sinks. The guest firewall admits public SSH only from `allowed_ssh_cidrs`, and every deploy confirms each management transport after apply; if the operator's public address changes during the node lifetime, the SSH transaction rolls back with `status-rpc-failed`, so update the tfvars, `plan`/`apply`, reissue the cleanup manifest and render the inventory before the next deploy. Complete [four-protocol acceptance](#acceptance-scope-and-completion) and guarded cleanup; report the actual client vantage and any untested environment.

For production, explicitly export the reviewed production selections in the shell that will run the new preflight:

```bash
# Replace with the reviewed production provider.
export PROVIDER='upcloud'
export ENV='prod'
# Reviewed production key.
export ANSIBLE_SSH_PRIVATE_KEY_FILE="$HOME/.ssh/vpn_deploy"
```

Repeat the applicable Terraform and deployment prerequisites with the production alias, secrets, promotion inputs and fresh failure-receipt sinks. Run and review a new production preflight before its deploy block. `ENV` selects the Terraform environment; it does not narrow Ansible inventory selection. Keep the explicit `ANSIBLE_LIMIT` and matching private mappings from the ordinary recipe for each environment.

Staging uses a different VPS, different REALITY keypair, different SNI target, and ideally a different operator SSH key. Don't ever test new Xray pre-release builds against prod users.

## What "verify" actually checks

`ansible/playbooks/verify.yml` asserts:

- cloud-init bootstrap marker present
- nftables config syntactically valid
- Xray config valid (`xray run -test -config`) and service active
- TCP/443 listening
- nginx -t passes (if P1 enabled)
- Hysteria service active and UDP/443 listening (if P2 UDP enabled)
- AmneziaWG interface up (if P2 AWG enabled)
- Snell service active and its listeners present (if Snell enabled)
- authenticated REALITY, XHTTP and Hysteria round trips for the enabled transports (if the watchdog is enabled)
- node capability manifest present and valid
- SSH refuses passwords and root login, and its effective algorithms match the baseline
- sysctl hardening in effect

After the playbook passes, `make verify` also runs `source-drift`.

If any of these fail, `make verify` exits non-zero. Don't sign off on a deploy until verify is green.

### Known-good tag

Each provider root exports `server_instance_sha256`, the SHA-256 digest of the provider instance ID. Use the reviewed provider plan and apply workflow to update the outputs before you render the inventory. The renderer requires this output. Run `make verify` again after you update the inventory. Version 1 receipts do not establish instance identity. Version 2 binds each alias to its provider, environment, instance digest, primary address and service address. If two inventories assign the same alias to different identities, correct the inventory before you tag the revision.

Each node has its own secrets file and overrides, so one unbounded `make verify` cannot cover the fleet. Instead, every passing `make verify` writes a receipt for each selected node to `KNOWN_GOOD_RECEIPTS_DIR` (default `~/.config/vpn-provision/known-good/<revision>/<alias>.json`), after `source-drift` passes; a failed receipt write prints a warning and leaves verify green, so it only withholds the tag. When every node runs the same clean revision and has passed `make verify` there, run `make tag-known-good` from that checkout. It creates an annotated tag `vpn-deploy-known-good-<UTC date-time>-<fleet digest>` on HEAD, whose message lists the verified nodes, only when every `vpn` host of every inventory in `KNOWN_GOOD_INVENTORIES` (default: the canonical generated inventory) has a receipt for this exact revision and deployable digest, younger than `KNOWN_GOOD_MAX_AGE_HOURS` (default 24). Otherwise it names each missing, stale or foreign receipt and creates no tag. To include another rendered inventory, such as a split-hop pair, add its path: `KNOWN_GOOD_INVENTORIES="ansible/inventory/generated.ini <pair-inventory>"`. The tag is local; push it with `git push origin <tag>` once reviewed. The weekly drift check then counts only later commits that change deployable paths.

## Verification

`make verify` runs the active post-deploy gates described under [What verify actually checks](#what-verify-actually-checks). `make security-verify` checks host hardening. `make smoke-test` exercises active REALITY, XHTTP, Hysteria2 and Snell paths on the host. Verify AmneziaWG and Naive separately from a client. A mixed profile reports partial coverage. A profile with only AmneziaWG or Naive cannot pass this host check. `make source-drift` must match the deployed revision. A client on the filtered side confirming each profile is separate evidence ([acceptance scope](#acceptance-scope-and-completion)).

## Rollback

Use [the rollback guide](rollback.md): level 1 is automatic recovery of the accepted generation, level 2 pins the previous Xray version, level 3 replaces the node. An interrupted protected-ingress or nginx publication transaction is recovered by the single deploy exception in the ordinary re-deploy recipe, not by rollback.

## Evidence to record

The deployed revision, provider and environment, the `dry-run` summary, the `verify`, `security-verify` and `smoke-test` results, and the acceptance scope actually observed. Record categories and exit codes; never addresses, client identifiers or decrypted values.

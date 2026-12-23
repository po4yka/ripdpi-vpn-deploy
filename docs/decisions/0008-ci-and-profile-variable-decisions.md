# 0008 — CI workflow and deploy-profile variable decisions

> **Status:** Current · **Type:** decision · **Tier:** —

Status: Accepted — 2026-12-04

## Context

This record covers two areas. The first is the GitHub Actions layer: the composite actions under `.github/actions/` and the workflows under `.github/workflows/`. The second is the Ansible variable layer under `ansible/group_vars/`: the canonical `all.yml` and the deploy profile files `vpn-*.yml`.

Until this record, the decisions below existed only as source comments. The repository comment ban removed those comments. The code they explained remains. Decisions that another page already records stay on that page and are not repeated here: see [the testing reference](../reference/testing.md) and [the deploy profile reference](../reference/deploy-profiles.md).

## Decision

### CI runner setup

#### Apt refresh reads only the signed Ubuntu archive

Every apt refresh on the hosted runner itself reads only `/etc/apt/sources.list.d/ubuntu.sources`, disables the other source parts, and sets `APT::Update::Error-Mode=any` so that every update error fails the step. The hosted runner image also lists third-party apt sources, and one of them has answered HTTP 403 and failed `apt-get update`. No CI job installs packages from those sources. The shared action, the disposable CI setup and the cloud-init job use the same options, so all runner refreshes fail the same way. Refreshes inside job containers use the container image's sources and are outside this rule.

Applies to: `.github/actions/apt-update/action.yml`, `.github/actions/setup-disposable-ci/action.yml`, the `cloud-init` job in `.github/workflows/ci.yml`.

#### Slow checks run after merge

Pull requests must finish their required checks in about five minutes. The longest native test alone takes about 18 minutes and one Molecule scenario about as long. No split of the work fixes that. These checks therefore run on `main` after the merge. The accepted cost is that such a defect can reach `main`. Three rules limit it: the next push repeats unverified checks, a red main opens an owner issue, and `make deploy` refuses an unverified commit.

The slow matrices have a `max-parallel` limit. Without it one main run takes almost all 40 hosted Linux slots of the account, and new pull requests wait in the queue. The limits make the main run longer.

Together the slow Linux matrices hold at most 14 slots. The native matrices set the length of the main run, at about 45 minutes. The Molecule matrices finish within that time at their limits, so higher Molecule limits take slots from pull requests and do not make the main run faster.

Applies to: `scripts/select-ci-checks.py`, `scripts/check-verified-source.py`, `.github/workflows/ci.yml`.

#### macOS checks do not gate main

The account runs at most five macOS jobs at a time, shared by all its repositories. On 2026-12-22 a complete main run waited more than 90 minutes for two short vpnd checks after every Linux check had passed, and `make deploy` refused the commit during that time. The checks therefore run in their own workflow: daily, and after a merge that changes vpnd or its installer. They open their own owner issue. The accepted cost is that a vpnd defect that appears only on macOS does not block a deployment. The daily run finds a defect that comes from another path.

Only a newer finished run of the workflow silences the alert of a run, not a newer commit of `main` and not a waiting run. Most merges start no macOS run, and a waiting run can be cancelled before it starts, so both would drop the alert.

Applies to: `.github/workflows/vpnd-macos.yml`, `scripts/notify-main-ci.cjs`.

#### Pull requests can merge behind main

One owner merges many small pull requests in a short time. With the up-to-date rule each merge made every other open pull request stale and restarted its checks, so auto-merge could not work through several of them. The rule is off. The accepted cost is that two pull requests can pass alone and break together. The main run tests every change since the last verified commit together, a red main opens an owner issue, and `make deploy` refuses an unverified commit.

Applies to: `.github/repository-policy.json`, `scripts/select-ci-checks.py`.

#### Runner disk cleanup removes tool trees in parallel

The action removes the unused preinstalled tool trees (dotnet, Android, GHC, Swift, PowerShell, Julia, CodeQL) as parallel background jobs, then waits for each one. The trees are independent. A measured sequential removal took more than one minute per CI job.

Applies to: `.github/actions/free-runner-disk/action.yml`.

#### Runner disk cleanup runs only before the observability disk preflights

Only the `observability_agent` queue boundary and the `observability_control_plane` disk guard refuse to run when free disk space falls under a reserve. The cleanup runs only in the matrix rows that execute those roles: Molecule rows with an `observability_` role, the `observability_` failure scenarios, and the `test-native-runtime` parts of the native runtime lane, which run `tests/unit/test_observability_p2_runtime.py`. The full-stack and transport acceptance lanes converge no observability role. They passed on `main` before the cleanup existed, with 85 GiB free on the hosted runner. The cleanup took 1.4 minutes in each job, and the native transport lanes are the critical path of a `main` run.

Applies to: `.github/workflows/ci.yml`, `tests/unit/test_ci_tooling_cache.py`.

#### Python and Galaxy caches do not weaken the pins

The shared Python setup enables the `setup-python` pip cache for `requirements.txt`, and the install still runs `pip install --require-hashes --no-deps`. A download-cache hit does not bypass pip's version and hash checks, so the cache does not weaken the supply-chain pin.

The Galaxy collection cache key contains the runner OS, the architecture, the Python version and the hash of both `requirements.txt` and `requirements.yml`, and it has no `restore-keys` fallback. `requirements.txt` pins `ansible-core`, which affects collection compatibility. Only an exact key match restores collections, so a job never restores a stale collection set.

Applies to: `.github/actions/setup-ci-python/action.yml`.

#### OpenTofu registry access has more retries and a longer timeout

CI sets `TF_REGISTRY_DISCOVERY_RETRY=5` and `TF_REGISTRY_CLIENT_TIMEOUT=30`. The OpenTofu registry client defaults to one retry and a 10-second timeout, which fails too often on hosted runners.

Applies to: `.github/workflows/ci.yml`.

#### Acceptance packages come from a fixed Ubuntu archive snapshot with retries

The transport runtime acceptance container installs its pinned nftables and nginx builds from the Ubuntu archive snapshot named in the job, with `Acquire::Retries=5`, `APT::Update::Error-Mode=any` and an outer loop of five attempts with backoff. The pinned builds exist only in the snapshot: the live archive keeps only the newest `noble-updates` build. The snapshot mirror has had outages of several minutes with 5xx answers during update or download, and `apt-get update` exits 0 on those errors unless `Error-Mode=any` is set. Packages that a failed attempt already fetched stay in the apt cache for the next attempt.

Applies to: the `transport-runtime-acceptance` job in `.github/workflows/ci.yml`.

### Job layout and time budgets

#### Ansible lint runs from the repository root

The CI `ansible-lint` step runs from the repository root with `ANSIBLE_CONFIG=ansible/ansible.cfg`, as `make validate` does. From the root, the root `.yamllint.yml` applies. A run inside `ansible/` lints YAML with a different profile.

Applies to: the `ansible` job in `.github/workflows/ci.yml`.

#### Job time limits follow measured runtimes

Each limit bounds a hung run below the platform default while it covers the measured work:

- Role Molecule jobs: 25 minutes. The slowest packed group took about 16 minutes.
- Native runtime integration: 40 minutes per part. Setup, the early AWG gates, one native part and cleanup share one job budget.
- Native transport runtime acceptance: 50 minutes. Cold artifact setup and the job's duration-balanced group (one of four) of native recovery cases share the job budget.
- Molecule failure scenarios: 30 minutes for `observability_control_plane`, 20 minutes for the other roles. The collector scenario includes native bootstrap, recovery and cleanup.

Applies to: the `molecule`, `native-runtime`, `transport-runtime-acceptance` and `molecule-failure-scenarios` jobs in `.github/workflows/ci.yml`.

#### Short Molecule roles share matrix entries

Short roles share matrix entries, packed by measured test time to about 9 minutes each. Packing holds fewer runner slots. `naive` and `observability_kuma` keep their own entries because they have role-specific steps: the native Naive build and the Kuma push-timing and encrypted-restore check.

Applies to: the `molecule` job in `.github/workflows/ci.yml`.

#### Native runtime parts are disjoint and complete

The native runtime lane has four parts: runtime group 1, runtime group 2, the XHTTP delivery matrix and the topology authenticated probes. Their union is the complete native runtime bundle and they do not overlap. A removed part drops native coverage without an error, and an overlap runs the same coverage twice.

Applies to: the `native-runtime` job in `.github/workflows/ci.yml`.

### Workflow permissions and supply chain

#### The selection job reads Actions runs and pull requests

The CI selection job keeps `actions: read` and `pull-requests: read`. It finds the merged pull request of a pushed `main` commit, then reads that pull request's CI run and job conclusions to decide whether the main push can reuse the run.

Applies to: the `selection` job in `.github/workflows/ci.yml`.

#### Workflow-level permissions stay read-only

The top-level `permissions` block grants only read scopes. Write scopes such as `security-events: write` and `id-token: write` are granted only at job level. This is least privilege, and the OSSF Scorecard Token-Permissions check rewards it. The Scorecard publishing service also rejects results from a workflow with any global write permission.

Applies to: `.github/workflows/codeql.yml`, `.github/workflows/scorecard.yml`.

#### Scorecard runs only on a public repository

The Scorecard analysis job runs only when `github.event.repository.visibility` is `public`, so it starts by itself when the repository becomes public. On a private repository the `GITHUB_TOKEN` cannot run the Scorecard queries, and the public results registry rejects the publish.

Applies to: `.github/workflows/scorecard.yml`.

#### Scorecard takes an optional dedicated token

`repo_token` uses the `SCORECARD_TOKEN` secret when it is set and falls back to `GITHUB_TOKEN`. `GITHUB_TOKEN` cannot evaluate the BranchProtection and Webhooks checks. The dedicated token enables them without becoming a requirement.

Applies to: `.github/workflows/scorecard.yml`.

#### Offline OpenTofu runs use a fixed public state passphrase

`tofu test` and the CI policy plan set `TF_VAR_state_passphrase` to a fixed literal that says it is not a secret. These runs encrypt only throwaway in-memory state or a throwaway plan. The value is public on purpose; secret scanners and reviewers must not treat it as a credential.

Applies to: the `tf-test` job in `.github/workflows/ci.yml`, `.github/workflows/tf-policy.yml`.

#### The CI policy plan uses a local backend override

The policy workflow writes `ci_policy_override.tf` with an empty local backend and runs `tofu init` without `-backend=false`. The policy plan has no state, so a local backend replaces the partial S3 backend for this plan only. `tofu plan` needs an initialized backend, so `-backend=false` makes the plan fail.

Applies to: `.github/workflows/tf-policy.yml`.

#### Trivy keeps its severity filter for SARIF output

Every gating Trivy image scan sets `limit-severities-for-sarif: true` together with `severity: HIGH,CRITICAL` and `exit-code: '1'`. Without it, trivy-action v0.31.0 drops the severity filter when it writes SARIF, so `exit-code` fires on MEDIUM and LOW findings too and the HIGH/CRITICAL gate no longer means what it says.

Applies to: `.github/workflows/image-scan.yml`, `.github/workflows/publish-molecule-debian13.yml`, `.github/workflows/publish-molecule-ubuntu2404.yml`, `.github/workflows/publish-observability-kuma.yml`.

#### Only image inputs select the blocking image scan

The scan result depends on the advisory database as well as on the repository. When every Ansible change, full-CI fallback and main push selected the scan, one new advisory for an unchanged digest failed unrelated runs: 21 of the 40 failed `ci.yml` runs from 2026-12-05 to 2026-12-22 failed only on image scans. A blocked unrelated change does not remove the finding. The scan therefore blocks only a PR that changes an image input, or whose changed paths are unknown. The daily scan keeps the same inventory and policy and reports new findings to the owner. The accepted cost is that an unrelated PR can merge while a pinned image has a known fixable finding, and that such a finding can wait up to one daily interval for its report.

Applies to: `scripts/select-ci-checks.py`, `.github/workflows/ci.yml`, `.github/workflows/daily-security.yml`.

#### Molecule image publication reuses the scanned build

The publish build step runs without `no-cache`, so it reuses the layers of the build that Trivy scanned. A later step requires the image configuration of the pushed digest to equal the scanned image. A `no-cache` publish build would push a rebuilt image that no scan saw, and the equality check would fail.

Applies to: `.github/workflows/publish-molecule-debian13.yml`, `.github/workflows/publish-molecule-ubuntu2404.yml`.

### Cross-repository contract sync

#### The client's vendored contract copy is checked for drift

`contract/` is the source of truth for the RIPDPI client contracts. The client repository `po4yka/RIPDPI` keeps a byte-identical copy under `core/data/src/test/resources/contract/`, and `contract-sync` fails on any difference. The copy is maintained by hand, so each repository can stay green against its own copy while the two drift apart. The check runs in the pull request that changes the contract, which stops drift at the source.

On `pull_request`, the job compares the client revision pinned in `.github/contract-client-git-sha.txt`. Scheduled and other runs compare client `main`. The pin lets a contract pull request name the matching client revision before the client pull request merges, so paired changes are checked before either merges. A weekly scheduled run finds drift that comes from client changes between runs of this repository.

Applies to: `.github/workflows/contract-sync.yml`, `.github/contract-client-git-sha.txt`.

#### Peer repository content is data only

The job fetches the client revision into a bare repository and reads it as data. It never checks out the client tree and never runs code from it. A pull request controls the pin, so the pin must not lead to foreign code running in this repository's CI.

Applies to: `.github/workflows/contract-sync.yml`.

#### Contract files are compared by Git blob id

The job compares each contract file by its Git blob id: `git hash-object --no-filters` on the local file against the peer tree entry, after a `--filter=blob:none` fetch. A blob id identifies the raw file bytes, so the comparison is byte-exact without a download of peer blobs.

Applies to: `.github/workflows/contract-sync.yml`.

#### The client-owned import fixture is not an orphan

The orphan check skips `client-import-bundle.golden.json` in the client's contract directory. The client owns that import test fixture, and it has no counterpart in `contract/`.

Applies to: `.github/workflows/contract-sync.yml`.

### Scheduled drift report

#### A missing known-good tag counts as drift

Any non-zero exit of `scripts/drift-since-tag.sh` sets `has_drift=true`. This includes exit 2, which the script returns when no `vpn-deploy-known-good-*` tag exists yet. The workflow then opens or updates the tracking issue, which prompts the operator to create the first tag.

Applies to: `.github/workflows/drift.yml`, `scripts/drift-since-tag.sh`.

#### A newline precedes the output delimiter

The step writes a newline after the truncated output (`head -c 60000`) and before the `DRIFT_EOF` delimiter. `head -c` can cut in the middle of a line. Without the newline the delimiter does not start its own line, and the multiline step output is malformed.

Applies to: `.github/workflows/drift.yml`.

### Deploy profile variables

#### A profile `vpn` map replaces the canonical map

A deploy profile file that sets `vpn` replaces the whole canonical `vpn` map from `all.yml`. Ansible group variables replace dictionaries and do not merge them. The `all.yml` map therefore applies only to hosts without a profile, and a key that a profile omits takes the consumer's `| default(...)` value. Profile authors declare complete maps, and consumers carry safe defaults.

Applies to: `ansible/group_vars/all.yml`, `ansible/group_vars/vpn-*.yml` (for example `ansible/group_vars/vpn-device-full-staging.yml`).

#### Shared definitions that must survive replacement live outside `vpn`

Values that every host needs, whatever its profile, are top-level variables, not `vpn` keys:

- `security_controls` holds host-hardening posture. `vpn` only selects which transport and service surfaces exist. A profile can change security policy without overloading the transport namespace, and a `vpn` map replacement does not reset it.
- `p0_reality_shapes` declares the two accepted P0 REALITY client shapes once. Xray consumes the flow member; watchdog consumes both members when it builds the authenticated client probe. Inside `vpn`, the shapes would vanish on every profile host.
- `p0_reality_flow_mode` holds the one canonical flow default. A profile overrides it with `vpn.xray_flow_mode` and a cohort with `flow_mode`; both inherit it when omitted. [The multi-cohort guide](../how-to/multi-cohort.md) states the precedence.

Applies to: `ansible/group_vars/all.yml`.

#### Runtime port defaults are independent of the provider-edge listener contract

The top-level port variables in `all.yml` are the only runtime defaults. Pre-task listener rendering and all transport consumers read them. Terraform's resolved `public_listener_contract` is a separate source: it is the provider-edge policy, and `site.yml` compares it with the rendered runtime manifest before any role converges. If one value derived from the other, a mismatch between the provider firewall and the host listeners would not show. Two independent sources compared fail-closed catch it.

Applies to: `ansible/group_vars/all.yml`, `ansible/playbooks/site.yml`, `ansible/playbooks/tasks/public-listener-preflight.yml`, `tests/unit/test_listener_contract.py`.

#### Optional-role listener ports default in group variables

Listener port defaults for optional roles are in `all.yml`, not in role defaults. A role-owned nested setting can override them. `site.yml` renders the listener manifest in pre-tasks, before roles load, so role defaults are not yet in scope. A port defined only in role defaults would be missing from the collision check and the provider-contract check.

Applies to: `ansible/group_vars/all.yml`.

#### A missing systemd unit is not alerted as failed

`observability_alert_policy` is one validated policy that the agents and the control plane use verbatim, so their thresholds stay identical. `node_systemd_unit_state` supplies only observed failures. The expected-target inventory decides absence. `required_systemd_units` lists units across all roles, so treating a missing unit as failed would raise false alerts for roles that a host does not enable.

Applies to: `ansible/group_vars/all.yml`, `ansible/roles/observability_agent/templates/prometheus.yml.j2`, `ansible/roles/observability_control_plane/templates/observability-alert-rules.yml.j2`.

#### Split-hop and staging profiles derive the served XHTTP origin

These profiles set `public_site_canonical_url` to the served XHTTP origin: `https://` with `nginx_xhttp.server_name`, plus `:<nginx_xhttp_public_port>` when that port is not 443. The Hysteria role asserts that `hysteria.masquerade_url` equals `public_site_canonical_url` exactly. For disposable staging, `scripts/ci-bootstrap-secrets.sh` writes the same origin to `hysteria.masquerade_url`. For the live split-hop pair, the bootstrap-secrets run must set `hysteria.masquerade_url` to the same origin.

Applies to: `ansible/group_vars/vpn-device-full-staging.yml`, `ansible/group_vars/vpn-split-hop-family-egress-live.yml`, `ansible/group_vars/vpn-split-hop-family-egress-staging.yml`, `ansible/group_vars/vpn-split-hop-ingress-live.yml`, `ansible/group_vars/vpn-split-hop-ingress-staging.yml`.

#### The live family-egress Node A moves the self-steal port to 8444

`vpn-split-hop-family-egress-live` sets `reality_self_steal_port: 8444`. The role default (8443) equals the default `nginx_xhttp_public_port`, nginx-xhttp is enabled on this profile, and the reality-self-steal role refuses a self-steal port that is a public listener.

Applies to: `ansible/group_vars/vpn-split-hop-family-egress-live.yml`, `ansible/roles/reality-self-steal/tasks/configure.yml`.

## Consequences

A change to these files must keep the following properties:

- Apt refreshes on the hosted runner read only the signed Ubuntu archive and fail on any update error. The pip and Galaxy caches never replace hash-checked installs or exact-key restores. The acceptance container keeps the snapshot, the retries and `Error-Mode=any` together.
- Top-level workflow permissions stay read-only. A new write scope goes on the job that needs it. A change that adds a global write scope breaks Scorecard publication.
- A Trivy step without `limit-severities-for-sarif: true` fails on MEDIUM and LOW findings. A Molecule publish step with `no-cache` publishes an image that no scan saw and fails the digest check.
- `contract-sync` never checks out or runs peer code. A contract pull request updates `.github/contract-client-git-sha.txt` to the matching client revision.
- A job limit changes only with a new measurement. Molecule packing changes when measured times change. A change to the native runtime parts keeps them disjoint and complete.
- A new deploy profile declares a complete `vpn` map. A value that every host needs goes outside `vpn`. A new optional-role listener port gets its default in `all.yml`, and the provider listener contract stays an independent input.
- The split-hop and staging profiles keep deriving `public_site_canonical_url` from the served XHTTP origin, and their secrets set the same `hysteria.masquerade_url`. If the derivation changes, `scripts/ci-bootstrap-secrets.sh` changes with it, or the Hysteria assert refuses the deploy.

## Alternatives considered

- Removing runner tool trees one after another: rejected, more than one minute slower per CI job.
- Installing the pinned acceptance packages from the live Ubuntu archive: rejected, the live archive keeps only the newest build.
- Linting Ansible from inside `ansible/`: rejected, it applies a different YAML profile.
- One Molecule job per role: rejected, it holds more runner slots. Packing `naive` or `observability_kuma` with other roles: rejected, they have role-specific setup steps.
- Write permissions at workflow level: rejected, least privilege and Scorecard publication both forbid it.
- Running `tofu init -backend=false` for the policy plan: rejected, `tofu plan` then fails.
- Checking out the client repository to compare files: rejected, it would run or expose foreign code under a pull-request-controlled pin.
- Deriving runtime ports from the provider listener contract, or the reverse: rejected, it hides a mismatch between the provider firewall and host listeners.
- Declaring optional-role ports in role defaults: rejected, pre-task listener rendering cannot see them.
- Treating a missing systemd unit as failed: rejected, it alerts on roles that a host does not enable.
- Keeping `security_controls`, `p0_reality_shapes` or the P0 flow default inside `vpn`: rejected, profile replacement removes them.

# 0016 — Egress, watchdog, observer image and operator-surface decisions

> **Status:** Current · **Type:** decision · **Tier:** —

Status: Accepted — 2026-12-04

## Context

This record covers the transport egress boundary (`ansible/roles/transport-egress`), the isolated vendor tunnel backend (`ansible/roles/warp-outbound`), the watchdog probe script and its Molecule scenarios (`ansible/roles/watchdog`), the Xray role (`ansible/roles/xray`), the shared listener manifest template (`ansible/templates`), the private observer image (`images/observability-kuma`), and the repository-root tooling: secret scanning (`.gitleaks.toml`), commit hooks (`.pre-commit-config.yaml`) and the operator `Makefile`.

The roles span tiers: `watchdog` and `xray` are CORE and `warp-outbound` is TACTICAL in [the tiering decision](0002-role-and-doc-tiering.md), which does not classify `transport-egress`. Most entries are tooling, so this record uses `—`.

These decisions were recorded only as source comments. The comment ban removed those comments. The code that the comments explained remains, so this record keeps the reasons. Decisions that a `docs/` page or test already records are not repeated here.

## Decision

### Transport egress

#### Deny data never denies a required destination, and is admitted on every run

The role derives `transport_egress_deny_required_destinations` from the hostname of the runtime canary URL and the host part of `xray.target`. Deny-data admission refuses pinned deny data that contains either destination. The role acquires and admits deny data on every run that is not check mode, also when the egress candidates are unchanged.

Why: runtime acceptance must reach the canary, and REALITY must reach its target. Deny data that lists either one breaks acceptance or the REALITY handshake. A changed canary destination can arrive with unchanged deny data, so admission must check the new destination against the old data.

Applies to: `ansible/roles/transport-egress/defaults/main.yml`, `ansible/roles/transport-egress/tasks/stage.yml`, `ansible/roles/transport-egress/tasks/destination-deny.yml`.

#### `prepare` never stops the normalizer

`generation.py prepare` stops the frontends and the gateways, but not the normalizer unit.

Why: `prepare` runs as the normalizer unit's `ExecStartPre`. If it stops the normalizer, it deadlocks or aborts the start that called it.

Applies to: `ansible/roles/transport-egress/files/generation.py`, `ansible/roles/transport-egress/templates/normalizer.service.j2`.

#### Resolver processes run many lookups, and a full pool replaces one process

Each resolver process starts one thread for each lookup. A lookup that no request waits for keeps its place until the resolver answers. When every place is held, the pool stops the process with the oldest lookup and starts a new one.

Why: with one lookup for each process, a recipient that asked for a few names without an answer took all four places and delayed every other recipient. `getaddrinfo` cannot be cancelled and can exceed its configured timeout, so only the end of a process frees a stuck lookup. New lookups go to the process with the fewest lookups, so the replaced process holds the oldest ones and a name that gets an answer is rarely affected. A kill at each timeout or disconnect would let one recipient stop the lookups of others.

Applies to: `scripts/transport_egress_normalizer.py`, `ansible/roles/transport-egress/templates/normalizer.service.j2`.

#### The controller rechecks published frontend credentials

In addition to the syntax and topology validation that the frontend roles do, the generation controller compares the private gateway credentials in each frontend's published configuration with the current generation. A mismatch refuses with `generation-frontend-credential-mismatch`.

Why: role validation proves that a configuration is valid. It does not prove that the installed configuration matches the listeners of this generation.

Applies to: `ansible/roles/transport-egress/files/generation.py`.

#### The Hysteria UDP-control probe names a numeric public resolver

For the `direct_hysteria` backend, the readiness probe's SOCKS5 UDP ASSOCIATE request carries a fixed numeric public resolver address and port 53. Other backends send the zero address and port 0.

Why: in the Hysteria convention, this field encodes a destination, not a source. The request therefore needs an admissible numeric public address. The probe sends no datagram to that address.

Applies to: `ansible/roles/transport-egress/files/generation.py`.

#### Unit syntax checks ignore dependency errors when WARP is enabled

The published-unit syntax check adds `--recursive-errors=no` to `systemd-analyze verify` when the WARP backend is enabled.

Why: the WARP gateway has `Requires=` on the vendor unit, and that unit stays masked until guarded activation. The check names every unit that it must verify, so dependency start jobs are not part of the syntax check.

Applies to: `ansible/roles/transport-egress/tasks/stage.yml`.

#### The deny-path Molecule fixture proves its own preconditions

The probe first connects directly to the fixture peer and requires an echo. Only then does it send the same payload through the frontend to the denied address and name. The fixture deny data uses `.invalid` URLs, and `prepare.yml` places the files under their digest names before converge.

Why: the direct echo proves that the peer accepts connections, so a missing echo through the frontend proves the deny range, not an absent peer. The role finds the digest-named files in place, so `get_url` never contacts the `.invalid` URLs and the scenario needs no network.

Applies to: `ansible/roles/transport-egress/molecule/default/probe.py`, `ansible/roles/transport-egress/molecule/default/vars/main.yml`, `ansible/roles/transport-egress/molecule/default/prepare.yml`.

### WARP outbound

#### The namespace ownership record exists before recreation and survives retirement

`namespace.py prepare` publishes a schema-2 ownership record for `warp-svc.service` before it recreates a missing namespace, and updates it after each owned step. Retirement publishes a retired schema-2 record. It does not delete the ownership state.

Why: after a reboot, the helper may recreate a missing namespace only from bounded ownership. Readmission and whole-route rollback also need that bounded ownership after retirement.

Applies to: `ansible/roles/warp-outbound/files/namespace.py`.

#### The signing key is acquired through checksum-pinned `get_url`, with a separate check-mode read

The key task uses `get_url` with `force: false` and the pinned sha256 checksum. In check mode, when that task reports a change, a `uri` task reads the upstream key bytes, and the pin assertion checks their hash.

Why: `get_url` keeps a key that matches the pin without a request, replaces a key that differs, and refuses a download that differs before it reaches `dest`. In check mode, `get_url` sends only a HEAD request and skips the checksum test.

Applies to: `ansible/roles/warp-outbound/tasks/prepare.yml`.

#### The vendor unit is masked before installation and stopped only when installed

The role masks `warp-svc.service` before package installation. It requests `stopped` only when a package version is already installed.

Why: masking works before the unit exists. Stopping a unit that does not exist fails.

Applies to: `ansible/roles/warp-outbound/tasks/prepare.yml`.

#### Check mode skips the package install when the repository source changes

In check mode, the role skips the `apt` install task when the repository source task reports a change.

Why: check mode cannot resolve the package before the repository source exists.

Applies to: `ansible/roles/warp-outbound/tasks/prepare.yml`.

#### Lifecycle units keep network and mount namespaces and administrative capabilities

The namespace and refresh units run as root with `RestrictNamespaces=net mnt` and the bounding set `CAP_NET_ADMIN CAP_SYS_ADMIN CAP_DAC_OVERRIDE`.

Why: these root lifecycle jobs exist to own the namespace and its nftables policy. A narrower sandbox removes the authority that is their purpose.

Applies to: `ansible/roles/warp-outbound/templates/namespace.service.j2`, `ansible/roles/warp-outbound/templates/refresh.service.j2`.

#### The vendor sandbox is an allowlist

The `warp-svc` drop-in mounts empty read-only file systems over `/etc`, `/var/lib`, `/var/log` and `/run`, and binds back only the vendor daemon's declared private state and the exact read-only files that it needs.

Why: the vendor daemon runs as root. The allowlist isolates that authority from host state.

Applies to: `ansible/roles/warp-outbound/templates/vendor-namespace.conf.j2`.

### Watchdog

#### The budget is read again after the probe lock is held

The script reads the budget state once at start and again after it acquires the `flock` on fd 9.

Why: a concurrent run can finish between the first read and the lock and publish a newer budget. The first read is then stale, and using it loses that run's counters.

Applies to: `ansible/roles/watchdog/templates/vpn-watchdog.sh.j2`.

#### A symlinked outage file is removed before replacement

`persist_outage` removes a symlink at the outage path before `mv -f` moves the new file into place.

Why: if the link points to a directory, `mv` follows it and writes the file inside that directory instead of replacing the link.

Applies to: `ansible/roles/watchdog/templates/vpn-watchdog.sh.j2`.

#### Bulk canary failures keep their transfer details

The bulk canary captures the `curl -w` output and records the exit code with `|| curl_rc=$?` instead of aborting. Failure details go into `probe_results`, not to standard output.

Why: `curl` prints the write-out also on failure, so a stalled transfer still reports its status and the bytes that moved in each direction. `probe()` discards the output of the function that it wraps; `probe_results` is what reaches the journal and the alert body.

Applies to: `ansible/roles/watchdog/templates/vpn-watchdog.sh.j2`.

#### A recovery attempt is reserved durably before it runs

The script increments the hourly and per-outage recovery counters and persists both before it starts recovery or sends a notification.

Why: if the run is killed during the external action, the attempt is still counted. Crashing runs therefore cannot bypass the restart budgets.

Applies to: `ansible/roles/watchdog/templates/vpn-watchdog.sh.j2`.

#### An active failure class alerts without the failure threshold

An active failure-class event, such as `policy_reject_spike`, is alert-worthy without `fail_threshold` consecutive failures. The script tests for an empty class set with the keys expansion `${!classes[*]}`, not with the array-length form.

Why: a failure class can be live while the listener still works. The array-length form starts with the two characters that open a Jinja2 comment, and this bash script is rendered through Jinja2.

Applies to: `ansible/roles/watchdog/templates/vpn-watchdog.sh.j2`.

#### The duplicate-credential negative test supplies the listener inputs

The duplicate-credential case in `verify.yml` sets `xray_port`, `xray_fallback_port` and the P0 shape inputs explicitly, and its rescue checks `ansible_failed_task.name`.

Why: Molecule verify does not inherit converge variables. Without the listener inputs, the role fails earlier, and the rescue records success for an unrelated error.

Applies to: `ansible/roles/watchdog/molecule/default/verify.yml`.

#### The failure scenario has no idempotence stage

The `failure` scenario's test sequence omits `idempotence`.

Why: the watchdog timer and state file change between two converge passes, so a second converge correctly reports changes.

Applies to: `ansible/roles/watchdog/molecule/failure/molecule.yml`.

### Xray

#### The log directory is claimed before its entries are inspected

`xray_log_setup.py` sets the log directory to `root:<xray group>` mode `0750` before it opens and inspects `access.log` and `error.log`.

Why: the claim first removes the runtime user's authority over directory entries. The user then cannot swap an entry between inspection and the later file grants.

Applies to: `ansible/roles/xray/files/xray_log_setup.py`.

#### The configuration is read-only to the runtime user

Under `ProtectSystem=strict`, `ReadWritePaths` lists only the log path and `/var/lib/xray`. The configuration directory stays root-owned and read-only.

Why: the runtime user must not be able to change its own configuration.

Applies to: `ansible/roles/xray/templates/xray.service.j2`.

#### Molecule verify asserts configuration with `jq`

The verify play extracts REALITY shortIds with `jq` and drops `REPLACE_*` placeholders. It does not use `slurp`, `from_json` and `selectattr`.

Why: `jq` is less fragile across Jinja2 and Ansible versions, and its output is auditable in the Molecule log.

Applies to: `ansible/roles/xray/molecule/default/verify.yml`.

### Listener manifest

#### Lookups of role-owned variables have a role-default fallback

A listener manifest lookup of a variable that only a role defines (`cdn_front`, `naive`, `split_hop_ingress`, `probe_matrix_target`) has a `default(...)` guard. Where the fallback is a value, such as the probe-matrix ports that fall back to `0`, it mirrors the owning role's `defaults/main.yml`. A change to such a role default must change the manifest fallback in the same change. Variables that `group_vars/all.yml` defines, such as `xray_port`, need no guard.

Why: the manifest renders in `site.yml` pre_tasks, where group variables are loaded but role defaults are not. An unguarded lookup of a role-owned variable fails or differs from the role's effective port.

Applies to: `ansible/templates/listener-manifest.json.j2`, `ansible/roles/*/defaults/main.yml`.

### Observer image

#### The health probe ignores a Kubernetes-injected port variable

When `UPTIME_KUMA_PORT` starts with `tcp://`, the health probe treats it as a Kubernetes service variable and ignores it. Port selection then uses `PORT`, then `3001`.

Why: Kubernetes injects `<SERVICE>_PORT=tcp://...` for a service named `uptime-kuma`, which overrides the application's own port variable. The image rebuilds the upstream probe and keeps this port selection.

Applies to: `images/observability-kuma/healthcheck.go`.

#### The runtime compatibility check is hermetic and uses the application's own code paths

The check runs inside the built image with no external network and no production data. It uses an in-memory SQLite database. It overrides the knex `sqlite3` dialect driver to load `@louislam/sqlite3`, as the application's `Database.connect` does. It loads every monitor and notification type, and it asserts that each unavailable client refuses a call. It renders the built `index.html` with `StatusPage.renderHTML` and replaces only `getStatusPageData`, which reads the database.

Why: the publisher runs the check before it publishes, so the check must not touch live services. A test with a different driver does not prove that the retained native binding loads. The server loads every type module at startup, so a type module that fails to load stops the observer. The dependency overrides give the CommonJS `cheerio` build an ESM-only `parse5`, so the status page rendering shows that the base image can load that combination.

Applies to: `images/observability-kuma/runtime-compatibility.cjs`, `.github/workflows/publish-observability-kuma.yml`.

#### A local adapter restores the one function that `domutils` 4 removed

`domutils-adapter` replaces the `domutils` package in the image. It exports the fixed `domutils` 4 release together with `isTag` from `domhandler`. The fixed release is installed under the alias `domutils-esm`, and its own manifest keeps the name `domutils` and the real version.

Why: the CVE-2026-145164 and CVE-2026-145165 fixes exist only in `domutils` 4.1.0 and later. The published `cheerio-select` 2.1.0 and `css-select` 5.2.2 read `isTag` from `domutils`, and version 4 does not export it, so an override alone stops every selector and the status page with a `TypeError`. The upstream `cheerio` and `cheerio-select` repositories use version 4, but no release contains that change. The alias keeps the real package visible to `npm audit` and Trivy, so a later finding is not hidden. The adapter is temporary: remove it when a published `cheerio` accepts `domutils` 4.

Applies to: `images/observability-kuma/package.json`, `images/observability-kuma/domutils-adapter/`.

#### Clients of unused monitor types are replaced, not patched

The image manifest points the client libraries of monitor and notification types outside the observer contract to one local package, `unavailable-client`. The package loads, and it throws when a caller uses it. `.npmrc` sets `install-links=true`, so that npm installs the package as a directory.

Why: the fleet uses only `push` monitors and Telegram, but the unused clients and packages were 46 percent of the lock and needed repeated security updates, for example for `mysql2`, `mongodb`, `tedious` and the `gamedig` XML parser. The published application loads all of them at startup, so they cannot be absent. A symbolic link in place of a base image directory leaves no layer whiteout, and the image scan then reports the hidden base image versions. `isomorphic-ws` and `node-cloudflared-tunnel` stay real, because the application uses them while it loads.

Applies to: `images/observability-kuma/package.json`, `images/observability-kuma/.npmrc`, `images/observability-kuma/unavailable-client/`.

### Secret scanning and commit hooks

#### The age secret-key rule uses the shorter keyword

The `age-secret-key` rule sets `keywords` to `age-secret-key-`, not `age-secret-key-1`. Its regex accepts the classic key form and the hybrid post-quantum `AGE-SECRET-KEY-PQ-` form.

Why: gitleaks applies the keyword prefilter before the regex. The keyword `age-secret-key-1` does not occur in a hybrid key, so gitleaks skips such a key before the regex runs.

Applies to: `.gitleaks.toml`.

#### Allowlist entries name single files

Example files, fixtures, synthetic Molecule inputs and rendered goldens are allowlisted by exact anchored path, one entry per file. No name pattern (such as `.example.`) and no directory exempts a file.

Why: a pattern or directory exemption silently stops scanning every future file that matches, including a file that holds real secret material. With one entry per file, a new file is scanned like any other.

Applies to: `.gitleaks.toml`.

#### File hooks run only at the pre-commit stage

`default_stages` is `[pre-commit]`.

Why: `make install-hooks` also installs the `commit-msg` hook type. Without a default stage, every file hook runs a second time against the commit message file.

Applies to: `.pre-commit-config.yaml`.

#### ansible-lint is not a commit hook

ansible-lint is not in the pre-commit hooks. It runs in `make validate` and in the `ansible` CI job.

Why: ansible-lint lints the whole `ansible/` tree and takes about a minute. That is too slow for every commit.

Applies to: `.pre-commit-config.yaml`.

#### Whitespace fixers skip snapshot goldens

`trailing-whitespace` and `end-of-file-fixer` exclude `^tests/snapshot/golden/`.

Why: goldens are exact template render output, and `snapshot-check` owns their bytes. A fixer that rewrites whitespace breaks the snapshot comparison.

Applies to: `.pre-commit-config.yaml`.

#### shellcheck runs natively through mise

The shellcheck hook replaces its upstream container execution with `language: system` and runs the pinned shellcheck through `mise exec`.

Why: native execution works for worktrees outside the bind mounts of the container VM, where a containerised hook cannot see the files.

Applies to: `.pre-commit-config.yaml`.

### Makefile operator surface

These rules apply to the goal groups that a later OpenSpec change, the Make input boundary (backlog item [Declare Makefile caller-input rules once per goal group](../backlog.md#declare-makefile-caller-input-rules-once-per-goal-group)), proposes to declare once per group. Until that change lands, the per-group blocks in the `Makefile` carry them.

#### Caller input is literal data

Each guarded goal group copies its caller inputs with `$(value ...)` before an include, an exported variable, an eager `:=` assignment or recipe expansion can expand them. Where a recipe reads caller data from the environment (`$${...}`) instead of `$(...)`, it never interpolates that data into recipe text. Some groups, such as `network-exposure-review`, also refuse values that contain `$` or quotes. Repository-defined default paths still expand normally, and the included fleet file stays trusted, executable Make configuration.

Why: a command-line Make value can contain Make function syntax, such as `$(shell ...)`. If Make expands it, the function runs on the operator machine or the CI runner before any script can validate the value. Operator paths, aliases, deployment labels, nonces and evidence paths are data. The same saved plan path must reach both the review and the apply of a blue-green run.

Applies to: `Makefile` goal groups for `observability-staging-acceptance`, Tailnet bootstrap, `network-exposure-review`, Tailnet network promotion, disposable liveness, unbound staging client retirement, the `ENV`/`PROVIDER` capture before the Terraform path assignments, `TF_PLAN_FILE`, `deploy`/`dry-run`/`deploy-canary` (`ANSIBLE_LIMIT`, `ANSIBLE_TAGS`, `SKIP_PRECHECK`, `SECRETS_FILE`, `ANSIBLE_EXTRA_VARS_FILE`), the collector coverage-silence inputs, `backup-configure`, `install-ssh-recovery`, `migrate-ssh-ownership`, the staging cleanup goals, and `verify-awg-dualstack-client-evidence`.

#### Credentials and one-use keys come only from the environment

Provider credentials, `TAILSCALE_AUTH_KEY` and the other ambient capabilities are accepted only with Make origin `environment` or `undefined`. A command-line or file origin fails before eager assignments, implicit exports or child-environment construction.

Why: a credential given as a Make value can carry Make syntax that expands during assignment or export, and command-line data enters implicit exports and recipe text, where it can leak. A one-use enrollment key must never travel as Make data.

Applies to: `Makefile` (Tailnet bootstrap, Tailnet recovery acceptance, Tailnet network promotion, unbound staging client retirement, staging provider credentials, and the deploy-path `TAILSCALE_AUTH_KEY` check).

#### Guarded goals expose a narrow, fixed input set

A guarded goal group accepts only its documented command-line variables, and most groups require exactly one goal. Tailnet recovery acceptance offers exactly two staging-only scenarios, selected by goal name (`staging-tailnet-controller-loss-test`, `staging-tailnet-reboot-recovery-test`); callers cannot select a fault. The staging cleanup goals stay separate from the free-form `destroy` surface and its `DESTROY_ARGS`, and refuse mixed goals.

Why: a generic action, environment or fault selector turns an acceptance coordinator or a staging-scoped operation into a general mutation surface. Mixing cleanup with the generic destroy goal lets free-form destroy arguments reach a staging-scoped operation.

Applies to: `Makefile` (`observability-staging-acceptance`, Tailnet recovery acceptance, `network-exposure-review`, `install-ssh-recovery`, unbound staging client retirement, `staging-cleanup-manifest`, `staging-cleanup-reissue`, `staging-destroy`).

#### Source identity is derived only by the controller

`deploy`, `dry-run`, `deploy-canary`, `install-ssh-recovery` and the other guarded goal groups clear `DEPLOY_SOURCE_REVISION` and `DEPLOYABLE_SOURCE_DIGEST` in Make. The controller computes both inside its sanitized environment after its privacy gate.

Why: a source identity supplied through Make can be forged or can carry Make syntax.

Applies to: `Makefile`.

#### `deploy-canary` sets `ENV` before the other defaults

When `deploy-canary` is a goal, `ENV` defaults to `canary` before the generic `prod` default applies.

Why: `SECRETS_FILE` and `SOPS_FILE` defaults derive from `ENV`, so they must name the canary files, not the production files.

Applies to: `Makefile`.

#### A failed known-good receipt write never fails a passed verify

`verify` records the known-good receipt with `|| echo warning`. A failed write only withholds the known-good tag.

Why: the verification result is the acceptance signal. Receipt bookkeeping must not turn a passed verify red.

Applies to: `Makefile`.

#### `install-ssh-recovery` has no Make prerequisites

The goal runs `scripts/install-sshd-recovery.py` directly.

Why: the controller itself checks `ANSIBLE_DEBUG`, the exact inventory alias and a clean source tree before it starts Ansible.

Applies to: `Makefile`, `scripts/install-sshd-recovery.py`.

#### Validation and tests share one backend-free OpenTofu data directory per root

`TF_VALIDATION_ENV` sets `TF_DATA_DIR` to `<root>/.terraform-env/.validation` and `TF_WORKSPACE` to `default`. `terraform-init` initialises every validation root there with `-backend=false`, and `validate` and `tf-test` both depend on `terraform-init` and use the same directory.

Why: providers install once per Make invocation, and `make -j` never runs two `init` commands against the same directory at the same time.

Applies to: `Makefile` (`TF_VALIDATION_ENV`, `terraform-init`, `validate`, `tf-test`).

#### The OpenTofu test state passphrase is public

`TF_TEST_STATE_PASSPHRASE` is a fixed, public, non-secret value. The CI workflows set the same value.

Why: OpenTofu tests encrypt only throwaway in-memory state, so the passphrase protects nothing.

Applies to: `Makefile`, `.github/workflows/ci.yml`, `.github/workflows/tf-policy.yml`.

## Consequences

A change to the code listed above must keep these properties:

- Transport egress: deny data cannot deny the canary or the REALITY target, and admission runs on every non-check run; `prepare` never stops the normalizer; the controller compares published frontend credentials; WARP-enabled unit checks keep `--recursive-errors=no`. If ignored, acceptance or REALITY breaks, the normalizer start deadlocks, or a stale frontend configuration passes readiness.
- WARP outbound: the ownership record exists before recreation and after retirement; check mode still verifies the key pin; the vendor unit is masked before installation. If ignored, reboot recovery and rollback lose their authority, a rotated upstream key passes a dry-run, or the vendor service starts on the host.
- Watchdog: the second budget read, the durable reservation and the symlink removal stay in place; the template keeps no Jinja2 comment opener. If ignored, restart budgets leak, a crash loop bypasses them, the outage counter lands in the wrong place, or the template fails to render.
- Xray: the directory claim precedes entry inspection, and the configuration stays outside `ReadWritePaths`.
- The listener manifest fallbacks for role-owned variables must follow role defaults. A missed update makes the collision and provider-contract checks test a different port than the role uses.
- The gitleaks keyword must match both age key forms, and allowlists stay per file. A broader entry silently stops secret scanning for new files.
- Every new Make goal that takes caller data must capture it literally, take credentials only from the environment and keep a fixed input set. A missed branch is unvalidated Make input in front of a command that can hold cloud credentials.

The existing allowlist does not fully meet the per-file rule: `tests/fixtures/age-recovery-shares/.*` exempts a whole directory, and several test entries have no `^` anchor.

## Alternatives considered

- WARP key acquisition: `get_url` alone was rejected, because in check mode it sends only HEAD and skips the checksum test.
- Xray Molecule assertions: `slurp` with `from_json` and `selectattr` was rejected as fragile across Jinja2 and Ansible versions.
- Watchdog emptiness test: the bash array-length form was rejected, because it opens a Jinja2 comment.
- gitleaks allowlist: a name-pattern or directory exemption was rejected, because it exempts future files.
- Commit hooks: ansible-lint as a commit hook was rejected as too slow; the containerised shellcheck hook was rejected, because it cannot see worktrees outside the VM bind mounts.
- Makefile: a generic action, environment or fault selector for the acceptance and cleanup goals was rejected, because it makes those goals a general mutation surface.

The comments recorded no other alternatives.

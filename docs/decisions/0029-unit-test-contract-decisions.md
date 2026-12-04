# 0029 — Unit test contract and fixture decisions

> **Status:** Current · **Type:** decision · **Tier:** —

Status: Accepted — 2026-12-04

## Context

This record covers the pytest suites in `tests/unit/` from `test_deploy_profile_guard.py` to `test_observability_control_plane_render.py`, and the production code that those tests pin: deploy profiles, playbooks, the subscription host field-report ingest, detectors, monitors, the observability alerting pipeline, CI install steps and Make recipes. Some of their non-obvious choices were recorded only as source comments. The comment ban removed those comments. This record keeps the decisions that no other document holds. It continues [ADR 0028](0028-unit-test-harness-decisions.md), which covers the earlier test files and sets the general rule for portable tests and native lanes. Decisions that already exist in [the tests design notes](../../tests/DESIGN-NOTES.md), [the scripts design notes](../../scripts/DESIGN-NOTES.md), [the subscription host notes](../../ansible/roles/subscription-host/CLAUDE.md), [the observability control plane notes](../../ansible/roles/observability_control_plane/CLAUDE.md), [the observability agent notes](../../ansible/roles/observability_agent/CLAUDE.md), [the naive role notes](../../ansible/roles/naive/CLAUDE.md), [the geodata role notes](../../ansible/roles/geodata/CLAUDE.md), [the protocol liveness reference](../reference/protocol-liveness.md), [the testing reference](../reference/testing.md) or [the fleet maintenance how-to](../how-to/fleet-maintenance.md) are not repeated here.

## Decision

### Deploy profiles and playbooks

#### Service profiles enable the local watchdog

Every service profile (`vpn-p1-web`, `vpn-p2-udp`) sets `vpn.enable_watchdog: true`. Of the three single-purpose production profiles, only `vpn-p0-minimal` sets it to `false`. A wedged nginx, Hysteria or AmneziaWG process does not recover by itself. The local watchdog restarts it.

Applies to: `ansible/group_vars/vpn-p1-web.yml`, `ansible/group_vars/vpn-p2-udp.yml`, `ansible/group_vars/vpn-p0-minimal.yml`, `tests/unit/test_deploy_profile_guard.py`.

#### The egress proxy play enables only Tailnet management

The egress proxy play sets every `vpn` toggle to `false` except `enable_tailnet_management`. The Tailnet role and the strict egress firewall need Tailnet management. No other runtime role belongs on the egress proxy host.

Applies to: `ansible/playbooks/egress-proxy.yml`, `tests/unit/test_egress_proxy_playbook.py`.

#### The secrets file check is the first pre-task of `site.yml`

`Ensure VPN_SECRETS_FILE was provided` is the first entry of `pre_tasks` and has the `always` tag. When `VPN_SECRETS_FILE` is not set, `vars_files` falls back to `secrets/prod.secrets.example.yaml`. Every later pre-task (transport, DNS-Morph, exposure gate) would then read example secrets instead of failing.

Applies to: `ansible/playbooks/site.yml`, `tests/unit/test_listener_contract.py`.

#### Model-news post-commit tasks sit within four positions of the commit

The test requires each post-commit model-news task to follow `Commit the ready protected ingress and egress composition` by at most four positions. The two public site tasks (remove replaced site bundles, retire the site publisher) also follow the commit and come before the model-news tasks. That is why the bound is the commit position plus four.

Applies to: `ansible/playbooks/site.yml`, `tests/unit/test_model_news.py`.

### Subscription host field reports

#### The field-report route answers errors with the uniform not-found page

The field-report location sets `proxy_intercept_errors on` and maps 401, 403, 405 and 501 to the vhost's uniform 404 page. A probe must not learn that the route exists from an unknown token or a refused method. The backend's own 501 page for an unsupported method would also name Python `http.server`.

Applies to: `ansible/roles/subscription-host/templates/subscription.conf.j2`, `tests/unit/test_field_report_ingest.py`.

#### The settings assertion refuses the example cohort token in both slots

The assertion refuses a `REPLACE_WITH_` placeholder, in any letter case, in `field_report.cohort_token` and in `field_report.previous_cohort_token`. Both placeholder spellings satisfy the token grammar, so only an explicit check keeps the public example value out of production. A rotation done before this check existed can already have moved the example value into the overlap slot.

Applies to: `ansible/roles/subscription-host/tasks/field-report.yml`, `tests/unit/test_field_report_ingest.py`.

#### The dataset loader reads bounded lines

The ingest reads the gzip ASN dataset with `readline(MAX_LINE_BYTES + 1)` and never reads an unbounded line. 256 MiB of digits with no line break compresses to less than 1 MiB. A small hostile file could otherwise use up the unit's 128M `MemoryMax`.

Applies to: `ansible/roles/subscription-host/files/vpn-field-report.py`, `tests/unit/test_field_report_ingest.py`.

#### A dataset refresh never replaces a stored version

When a refresh yields a `dataset_version` that is already in the cache, the script refuses to replace the cached copy. A committed pin names that copy by hash. A different build of the same version would break the pin.

Applies to: `scripts/refresh-ip-asn-dataset.sh`, `tests/unit/test_field_report_ingest.py`.

#### Stall shapes have their own series cap

Stall label sets are capped at `max_series // 8` (`STALL_SHARE`). Further shapes fold into one `unknown` set per protocol. Attempts and failures keep their own label sets. A stall shape multiplies direction, end mode and byte bucket. Without a separate small cap, stall shapes would use up the shared label-set budget.

Applies to: `ansible/roles/subscription-host/files/vpn-field-report.py`, `tests/unit/test_field_report_ingest.py`.

#### Placeholder fixtures are built by joining parts

Tests build placeholder token strings with `'_'.join(...)` instead of a literal. `scripts/pre-commit-placeholder-scan.py` would otherwise flag the fixture as a leaked `REPLACE_WITH_` placeholder.

Applies to: `tests/unit/test_field_report_ingest.py`.

#### Unix socket fixtures live in a short `/tmp` directory

A test that binds a Unix socket creates it in a `tempfile.TemporaryDirectory(dir="/tmp")`, not in pytest's `tmp_path`. macOS limits a Unix socket path to 104 bytes, and a `tmp_path` path can be longer.

Applies to: `tests/unit/test_field_report_ingest.py`.

### Detectors, monitors and alerting

#### A scanner reset is not a honeypot input error

The honeypot handler ignores `ConnectionError` on receive and does not count it as an input error. `ObservabilityDetectorError` fires on any input error increase with `for: 0m`, so one scanner RST would page.

Applies to: `ansible/roles/honeypot/templates/honeypot.py.j2`, `tests/unit/test_honeypot_connection_deadline.py`.

#### A failed state read does not advance the blue failure streak

When the warm-spare watcher cannot read the blue service address, it sends one `monitoring degraded` alert and exits. It does not create or advance `blue-failed-streak`. A failed read is not a reachability verdict. Counting it would start a promotion on a monitoring fault instead of on node unreachability.

Applies to: `scripts/warm-spare-watcher.sh`, `tests/unit/test_liveness_rotation_gate.py`.

#### The protocol liveness monitor has no plaintext override

Production admits only a real HTTPS notification origin through `https_origin` and `open_no_redirect`. No environment flag allows plaintext. The test injects its local transport inside the test process only. Do not add a test-only switch to production code.

Applies to: `scripts/monitor-protocol-liveness.py`, `tests/unit/test_monitor_protocol_liveness.py`.

#### REALITY target monitor tests split orchestration from native TLS evidence

`test_monitor_reality_target.py` tests state and alert orchestration with categorical probe inputs. `test_validate_reality_target.py` tests native TLS and deadline evidence. The orchestration tests stay independent of native TLS behaviour.

Applies to: `tests/unit/test_monitor_reality_target.py`, `tests/unit/test_validate_reality_target.py`.

#### The expected source identity comes from the operator checkout

The agent's expected source identity is evaluated at deploy time from `DEPLOY_SOURCE_REVISION` and `DEPLOYABLE_SOURCE_DIGEST` in the operator checkout environment. An explicitly set `observability_agent_expected_source_revision` or `observability_agent_expected_deployable_digest` still takes precedence; no profile sets one. A static vars value kept the agent on an old candidate after every rollout.

Applies to: `ansible/roles/observability_agent/tasks/main.yml`, `tests/unit/test_observability_agent_render.py`.

#### Expected-target inhibition is equal on `role`

The Alertmanager rule in which `ObservabilityExpectedTargetMissing` inhibits `ObservabilityRequiredFamilyMissing_*` lists `role` in `equal`, beside `environment`, `node` and `component`. Without `role`, a lost target of one role on a node would inhibit, and hide, a partial loss of another role on the same node.

Applies to: `ansible/roles/observability_control_plane/templates/observability-alertmanager.yml.j2`, `tests/unit/test_observability_control_plane_alerting.py`.

#### Pinned alert annotations must pass the relay bounds

Every annotation set that the promtool cases pin must be accepted by the Telegram relay. The relay refuses an annotation set outside its bounds, and that alert never reaches the operator.

Applies to: `ansible/roles/observability_control_plane/templates/observability-alert-rules.test.yml.j2`, `ansible/roles/observability_control_plane/files/observability-telegram-relay.py`, `tests/unit/test_observability_control_plane_alerting.py`.

#### The alerting transaction matrix disables the dead-man pipeline

The token rotation transaction matrix sets `alerting.deadman.enabled` to `false`. It exercises only the Alertmanager, relay and silence gateway topology. The matrix predates the independent dead-man pipeline, which has its own tests.

Applies to: `tests/unit/test_observability_control_plane_alerting.py`.

#### One 120-second timeout bounds the alerting Ansible run in tests

The `ansible-playbook` subprocess timeout of 120 seconds bounds the full transaction, rollback included. The per-helper and readiness deadlines in the copied tasks stay as in production. The test does not change production deadlines to bound itself.

Applies to: `tests/unit/test_observability_control_plane_alerting.py`.

### CI, Make and tooling

#### Release download retries exempt the hosts that never timed out

Every `curl` download in a CI workflow or composite action uses `--retry 4 --retry-delay 10 --retry-max-time 480` with a per-attempt `--max-time`; these fetch GitHub release archives. In the Ansible roles, every `get_url` task retries its 60-second attempt five times, 10 seconds apart, except downloads from `go.dev`, `pkgs.tailscale.com` and `pkg.cloudflareclient.com`. Only GitHub release fetches timed out in CI, so a longer retry budget for the other hosts has no justification.

Applies to: `ansible/roles/*/tasks/` (`get_url` tasks), `.github/workflows/`, `.github/actions/`, `tests/unit/test_download_retries.py` (`OTHER_HOSTS`).

#### gitleaks installs from a pinned, checksummed release archive

CI installs gitleaks from `gitleaks_${GITLEAKS_VERSION}_linux_x64.tar.gz`, verified against `GITLEAKS_SHA256`, and never with `go install`. The leak-detection tool itself must have a verified supply chain, as the zizmor install has.

Applies to: `.github/workflows/ci.yml`, `tests/unit/test_gitleaks_rules.py`.

#### The age identity leak test commits only the secret line

The fixture commits only the `AGE-` secret key line from the `age-keygen` output. The public key comment line would trip the unrelated `generic-api-key` rule and hide whether the age rule fired.

Applies to: `tests/unit/test_gitleaks_rules.py`.

#### Make-driven tests pin fleet inputs as command-line assignments

A test that runs a Make recipe which reads fleet inputs passes `HOSTS`, `COHORTS`, `SOPS_FILES` and `SOPS_FILE` as command-line assignments, not as environment variables. The Makefile includes the operator-local `.fleet.mk`, and its assignments override the environment. Only command-line assignments override both.

Applies to: `tests/unit/test_emit_singbox_roundtrip.py` (`_make_fleet_pins`).

#### The deploy-canary test stages an including `./Makefile`

The test writes a `./Makefile` in its temporary directory that includes the repository Makefile. It does not use `make -f`. The `deploy-canary` recipe recurses with plain `$(MAKE)`, which reads `./Makefile` and not the `-f` path.

Applies to: `tests/unit/test_make_strict_gates.py`, `Makefile` (`deploy-canary`).

#### Documented shell blocks can be pasted into zsh

Shell blocks in tracked Markdown must not use `read -p` or `read -a` (`BASH_ONLY_READ`). Operators paste these blocks into zsh. In zsh, `read -p` reads from the coprocess and `-a` is not a valid option. Markdown under `plans/` is excluded: it holds finished implementation plans whose code blocks show file content, not commands to paste.

Applies to: `tests/unit/test_docs_index.py`.

#### Idle-cycle timing does not use `date +%N`

The idle-cycle measurement script gets milliseconds from Python `time.time_ns()`, not from `date +%s%3N`. BSD and macOS `date` do not support `%N` and print it literally. The test stubs `date` to print that literal output.

Applies to: `scripts/idle-cycle-measure.sh`, `tests/unit/test_idle_cycle_measure.py`.

#### The liveness executor owns the Colima config checks

The executor starts Colima under `umask 077` and then refuses a profile config with any group or other permission bit. Colima 0.10 leaves the config file mode to the caller's umask, so a permissive umask gives a world-readable config. The executor reads `portForwarder` only from the top level of `colima.yaml`. Colima uses the top-level key; a nested `network.portForwarder` has no effect, so accepting it would leave forwarding enabled.

Applies to: `scripts/disposable_liveness_executor.py`, `tests/unit/test_disposable_liveness_executor.py`.

#### Molecule listener checks use only this checkout and the scenario's own inputs

- The published scenario's `requirements-file` must resolve to this checkout's `requirements.yml`. An existence check can accept another checkout's file when this repository is inside a worktree directory.
- The published listener contract test renders from the scenario's own variables, not from `merge_render_vars()`. That helper adds `group_vars/all.yml` inputs that can hide a variable missing from Molecule's isolated inventory.
- Observed and expected listener manifests are compared on enabled entries only, as the production validator does. Static defaults can add disabled records (for example Snell variants) that expose no port.

Applies to: `tests/unit/test_molecule_dependencies.py`, `scripts/check-listener-contract.py`.

### Native and portable test boundaries

#### Portable tests stop at privileged boundaries

These cases apply the portable-and-native rule of [ADR 0028](0028-unit-test-harness-decisions.md):

- The portable device lifecycle probe runtime returns fixture binaries directly. Production `Runtime.binary` requires the binary and every ancestor to belong to the effective user with no group or other write. A non-root workstation test cannot meet this for fixture paths. Native cases keep the admission, and it has its own tests.
- The portable nginx transaction test raises at `nginx_master` to observe publisher selection before any platform-specific operation. The native lane proves the real reload and listener retirement.

Applies to: `tests/unit/test_device_lifecycle_probe.py` (`PortableRuntime`), `tests/unit/test_nginx_site_transaction.py`, `scripts/device_lifecycle_probe_worker.py`.

#### The native Unbound config lives under `/etc/unbound`

The native Unbound test writes its rendered configuration as one exact disposable file under `/etc/unbound`, not under `tmp_path`. It never changes the AppArmor profile. The distribution AppArmor profile for unbound admits configuration only under `/etc/unbound`.

Applies to: `tests/unit/test_dns_morph_unbound_native.py`.

#### The geodata recovery test waits out the restart burst window

Between deliberate multi-restart faults, the test sleeps 11 seconds. It does not relax the unit's start-limit guard. The default systemd burst window (`StartLimitIntervalSec` 10 seconds) would otherwise hit the start limit, and the guard must stay real.

Applies to: `tests/unit/test_geodata_recovery_native.py`.

#### The liveness receiver fixture lives under the home directory

The receiver fixture is created below the user's home directory. The production receiver refuses any group- or other-writable ancestor, sticky `/tmp` included. A `tmp_path` fixture would need weaker checks.

Applies to: `tests/unit/test_install_liveness_sentinel.py` (`receiver_root`), `scripts/install_liveness_sentinel.py`.

#### The failed-CONNECT privacy test uses a double-dot target

The test targets `bad..invalid:443`. A double dot fails Go's domain name validation locally. This gives a real 502 without external DNS or a routable upstream.

Applies to: `tests/unit/test_naive_native.py`.

#### The HTTP/2 stream reset test builds its own frames

The test builds minimal standards-compliant HTTP/2 frames with literal HPACK fields (no dynamic table, no Huffman coding). It does not use an HTTP/2 client library, so one native test adds no client dependency.

Applies to: `tests/unit/test_naive_native.py`.

#### The reconvergence fixture refuses foreign-owned site trees

The fixture refuses a site tree with a foreign UID or GID before any service or role change. A root `copytree` keeps bytes, modes and times but not foreign ownership, so a restore of such a tree would lose data.

Applies to: `tests/unit/test_nginx_disabled_owner_reconvergence.py`.

#### The unchanged-rerun check waits for the deferred nginx reload

The test waits for nginx to adopt the new worker pool before it records the workers for the unchanged rerun. The role's first public site writes notify a deferred reload. A measurement before it sees the old pool.

Applies to: `tests/unit/test_nginx_disabled_owner_reconvergence.py`.

#### Native nginx validation keeps the kernel's low-port threshold

The native test uses a private validation config and does not lower `net.ipv4.ip_unprivileged_port_start`. The candidate validation must meet the default privileged-port threshold, as in production.

Applies to: `tests/unit/test_nginx_transaction_native.py`.

#### The native interruption wrapper never fakes helper success

The interruption wrapper pauses only after real helper operations around permanent publication and activation. A faked success would not prove crash recovery of the real helper.

Applies to: `tests/unit/test_nginx_transaction_native.py`.

#### Agent script fixtures use a private `__import__`

The test executes the agent script in a namespace whose `__import__` returns fixture modules. Changes to shared standard-library modules would leak fixtures into other tests in the same worker.

Applies to: `tests/unit/test_observability_agent_render.py`.

#### SGID fixtures take the process group before `chmod 03775`

A fixture that gives a shared textfile directory mode `03775` first calls `os.chown` with `os.getgid()` on it, then asserts the mode. On BSD and macOS a new directory takes the group of its parent, and the test process may not belong to that group. `chmod` then clears the SGID bit without an error, and the test would run against a directory that production never has.

Applies to: `tests/unit/test_observability_authority_snapshot.py`, `tests/unit/test_observability_control_plane_expected_targets.py`.

## Consequences

A change to this code or these tests must keep each property above. The production properties are the service-profile watchdog, the egress play toggles, the first `site.yml` pre-task, the field-report error mapping and placeholder refusal, bounded dataset reads, immutable dataset versions, the stall series cap, honeypot reset accounting, the warm-spare streak rule, HTTPS-only notification, operator-checkout source identity, `role` in the inhibit rule, relay-safe annotations, the host-scoped download retry policy, the checksummed gitleaks install, Python-based idle-cycle timing and the Colima config checks. A test that pins one of them is often its only guard.

If a change ignores these decisions, a test passes for the wrong reason or production regresses quietly. A late secrets check lets pre-tasks read example secrets. A missing placeholder check deploys the public example token. An unbounded line read lets a small file exhaust the ingest unit. A replaced dataset breaks its committed pin. A counted scanner reset pages the operator. A counted failed read can start a promotion. A refused annotation drops an alert without a trace. Fleet inputs passed through the environment let a local `.fleet.mk` change what a test reads. A fixture under `tmp_path` fails on macOS or forces weaker production checks. An SGID fixture that skips the group change loses the bit on macOS without an error.

## Alternatives considered

- Relaxing the unit's start-limit guard in the geodata recovery test: rejected, because the guard must stay real.
- Lowering `net.ipv4.ip_unprivileged_port_start` for native nginx validation: rejected, because production validation meets the default threshold.
- A test-only plaintext switch in the protocol liveness monitor: rejected, because production must admit only HTTPS.
- An HTTP/2 client library for the stream reset test: rejected, because it adds a dependency for one native test.
- `make -f` for the deploy-canary test: rejected, because the recipe's `$(MAKE)` reads `./Makefile`.
- `merge_render_vars()` for the published listener contract: rejected, because it hides inputs missing from Molecule's inventory.
- Applying the release download retries to every download host: rejected, because only GitHub release fetches timed out.
- Per-stage changes to production deadlines to bound the alerting test: rejected in favour of one subprocess timeout.

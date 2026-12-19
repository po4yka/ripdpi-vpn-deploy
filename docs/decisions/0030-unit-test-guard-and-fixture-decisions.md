# 0030 — Unit test guard and fixture decisions

> **Status:** Current · **Type:** decision · **Tier:** —

Status: Accepted — 2026-12-04

## Context

This record covers the pytest suites in `tests/unit/` from the later cases of `test_observability_control_plane_render.py` to `test_render_inventory.py`, and the production code that those tests pin: the observability collector, relay and canary, the operator verbs and ops receipts, the probe drivers and the liveness sentinel, the provider lifecycle harness, the listener contract, the probe target, Snell, Naive and Hysteria templates, the public site generator and some CI workflows. Some of their non-obvious choices were recorded only as source comments. The comment ban removed those comments. This record keeps the decisions that no other document holds. It continues [ADR 0028](0028-unit-test-harness-decisions.md) and [ADR 0029](0029-unit-test-contract-decisions.md). Decisions that already exist in [the observability operations reference](../reference/observability-operations.md), [the branch protection how-to](../how-to/branch-protection.md), [ADR 0009](0009-ansible-fixture-playbook-awg-backup-decisions.md), [ADR 0012](0012-observability-and-xhttp-frontend-decisions.md), [ADR 0013](0013-observability-ratelimit-and-site-role-decisions.md), [ADR 0021](0021-operator-tooling-and-probe-script-decisions.md) or [ADR 0024](0024-operator-script-decisions.md) are not repeated here.

## Decision

### Observability collector and pipeline

#### The control-plane precondition assert is `no_log`

The assert that checks the complete control-plane contract, including TLS and mTLS material, sets `no_log: true`. Its failure message is therefore hidden. Tests prove the refusal from the play recap: a non-zero exit with `changed=0`. They do not match the message text.

Applies to: `ansible/roles/observability_control_plane/tasks/enable.yml`, `tests/unit/test_observability_control_plane_render.py`.

#### `relay_series_per_node` may be omitted but is never zero

A complete private mapping may omit `relay_series_per_node`; the role then uses 2200. An explicit value must be from 1 to 30000. Zero is refused, because vmagent reads a zero series limit as no limit.

Applies to: `ansible/roles/observability_control_plane/tasks/enable.yml`, `ansible/roles/observability_control_plane/defaults/main.yml`, `tests/unit/test_observability_control_plane_render.py`.

#### The pipeline canary refreshes faster than its Kuma producer

The worst-case canary refresh is `max(rule group interval, Prometheus resend delay) + Alertmanager repeat_interval`, with `group_interval <= repeat_interval`. Two refreshes must fit in the pipeline producer period (`OnUnitActiveSec`). One refresh plus one rule evaluation interval must stay under 150 seconds.

Reason: Prometheus forwards a new evaluation only after the larger of its evaluation interval and its resend delay, and Alertmanager delivers it at its next repeat tick. The relay accepts each evaluation once, and the producer consumes each receipt once. Without a new receipt between two producer runs, the Kuma pipeline monitor misses a heartbeat. The producer also refuses a receipt older than 150 seconds.

Applies to: `ansible/roles/observability_control_plane/templates/observability-alert-rules.yml.j2` (canary group), `ansible/roles/observability_control_plane/templates/observability-alertmanager.yml.j2` (canary route), `ansible/roles/observability_control_plane/templates/observability-prometheus.service.j2` (`--rules.alert.resend-delay`), `ansible/roles/observability_kuma/templates/observability-push.timer.j2`, `ansible/roles/observability_kuma/files/observability-push.py`, `tests/unit/test_observability_telegram_delivery.py`.

#### Topology public listeners carry no address family

The generated observability topology lists each public listener without its address family: `render-inventory.sh` removes `family` and drops null fields, which leaves `name`, `protocol` and `port` or `port_range`. The address family stays in the provider listener contract that the firewall uses.

Reason: the topology schema listener object has `additionalProperties: false` and no `family` field, so a listener with a family fails schema validation.

Applies to: `scripts/render-inventory.sh`, `contract/observability-topology.schema.json`, `tests/unit/test_observability_topology.py`.

#### Staging acceptance execute traces are an independent reference

The expected per-step execute traces were recorded from the single-function executor before it was split by step, and were checked against that source. In a trace, `77` stands for the approval's `deadline_seconds`. Do not regenerate the traces from the current code: they pin behaviour equivalence across the split, and a regenerated copy loses that independent reference.

Applies to: `tests/unit/test_observability_staging_acceptance.py` (`_EXECUTE_TRACES`).

#### Owner alert posts allow an exact field set

The silence gateway accepts an owner's alert post only when every alert has no field outside the exact set `labels`, `annotations`, `startsAt` and `endsAt`. A field name that differs only by letter case, such as `Labels`, is refused like any other unknown field. The test posts the synthetic drill with fleet labels under `Labels` and expects HTTP 400.

Reason: Alertmanager decodes JSON field names without regard to case. A check that read only the exact `labels` key and ignored other keys would validate the drill labels while Alertmanager took the fleet labels from the case-variant key.

Applies to: `ansible/roles/observability_control_plane/files/observability-silence-gateway.py` (`validate_drill_alerts`), `tests/unit/test_observability_silence_gateway.py` (`test_owner_alert_posts_are_limited_to_the_synthetic_drill`).

### Observability test fixtures

#### The Remote Write fixture is hand-encoded

The test encodes Prometheus Remote Write v1 protobuf by hand: `WriteRequest.timeseries` (1), `TimeSeries.labels` (1) and `samples` (2), `Label.name` (1) and `value` (2), `Sample.value` (1, double) and `timestamp` (2, varint), with one sample in each timeseries message. It compresses the payload as one unframed Snappy literal after the uncompressed-length varint: the tag holds the literal length minus one inline when that value is below 60; otherwise the tag value is `59 + width`, followed by the length minus one in `width` little-endian bytes.

Reason: a single literal is valid unframed Snappy, and the hand encoding matches the wire format that the pinned receiver parses. The test needs no protobuf or compression dependency.

Applies to: `tests/unit/test_observability_remote_write_order.py` (`_write_payload`).

#### Receiver readiness retries only the expected startup errors

The readiness loop retries HTTP 503 and loopback connection refusals or timeouts. One 15-second deadline bounds all retries. Any other error is raised.

Reason: Prometheus returns 503 until TSDB startup and WAL replay finish, and the loopback listener can refuse or time out while it starts.

Applies to: `tests/unit/test_observability_remote_write_order.py` (`_receiver`).

#### The oversized-request server ignores close errors

The TLS server fixture ignores `OSError` when it closes the TLS connection. The client can abort the oversized request before the server cleans up.

Applies to: `tests/unit/test_observability_control_plane_render.py`.

#### The `fstat` fake changes only the credential inode

The fake returns altered metadata only for the descriptor whose `(st_dev, st_ino)` equals the credential file. Every other descriptor gets real metadata.

Reason: `os.fstat` is process-global, and pytest output capture also calls it. A fake for every descriptor breaks pytest itself.

Applies to: `tests/unit/test_observability_silence_gateway.py` (`_fake_credential_fstat`).

#### Ancestry-checked fixtures make their own ancestry safe

Tests of root-only ancestry checks control the ancestry that the check walks:

- The gateway token reader test maps the filesystem root `/` to `tmp_path` in its `os.open` fake, so traversal starts at the fixture root. On macOS the ancestors of the pytest temporary directory can be writable by the user, and the production check refuses them.
- The native policy-ratelimit lifecycle test removes group and other write from the script's parent directory before it runs, and restores the original mode after. Disposable CI runners can provide a world-writable executable directory, which the role's root-only ancestry check rejects.

Applies to: `tests/unit/test_observability_operator.py` (`test_gateway_token_reader_requires_private_regular_anchored_file`), `tests/unit/test_observability_p2_runtime.py`.

### Operator verbs, receipts and CI

#### The exact-node alias refuses a trailing newline

Make's `require-exact-node` and the vpnd rotation builder refuse an alias that ends with a newline. The play's alias regex alone accepts it, because the `$` of Python `re` also matches before a final newline. The tests derive the play pattern from `exact-node.yml` and expect the two front ends to accept exactly the play matches without a final newline.

Applies to: `Makefile` (`require-exact-node`), `vpnd/src/vpnd/runner/ansible.py`, `ansible/playbooks/tasks/exact-node.yml`, `tests/unit/test_operator_verb_scope.py`.

#### Runbook sequence tests run in their own session

The outer `bash` that stands in for the operator's interactive shell traps INT, QUIT, TERM and HUP, and runs with `start_new_session=True`. Like an interactive shell, it survives the signal and reports the status of the sequence. Its own session keeps a group-wide signal from reaching pytest or other processes.

Applies to: `tests/unit/test_operator_verb_scope.py` (`run_guarded_sequence`).

#### Ops receipts tolerate a re-run under the same run ID

A recorded failure of a read-only request can be recorded again under the same run ID, so a later attempt can replace it. A success is never replaced: the next claim skips the request, and `record` refuses it. A recorded failure of a mutation is never replaced; the next claim refuses with `mutation-needs-reconciliation`.

Reason: GitHub Actions "Re-run failed jobs" repeats the record job under the same run ID after the route claim, so the run ID alone does not distinguish attempts. A failed mutation can leave partial live state, which needs reconciliation before another attempt.

Applies to: `scripts/ops_execution.py` (`record`, `claim`), `tests/unit/test_ops_execution.py`.

#### The PR title job checks out full history

The `pr-title` job uses `fetch-depth: 0`. The commit-subject check runs `git log <base>..<head>`, which needs the base commit, the head commit and the history between them. The default shallow checkout holds only one commit.

Applies to: `.github/workflows/pr-title.yml`, `scripts/check-pr-title.py`, `tests/unit/test_pr_title.py`.

#### The placeholder scan covers the reproducible-build workflow

`.github/workflows/reproducible-build.yml` is not on the allowlist of `scripts/pre-commit-placeholder-scan.py`. The workflow reads real pins from `scripts/security-runtime-artifacts.json` and `scripts/scan-reality-targets.sh` and names no placeholder. When it read placeholder digests, its jobs skipped and reported success instead of failing. A placeholder that returns to the workflow must therefore fail the scan.

Applies to: `scripts/pre-commit-placeholder-scan.py`, `tests/unit/test_pre_commit_placeholder_scan.py`.

#### A repository variable gates the optional Ubuntu deploy

The `ubuntu2404` entry of the real deploy matrix is selected from the repository variable `CI_REAL_DEPLOY_UBUNTU24` during matrix expansion. GitHub Actions exposes repository variables during matrix expansion but not secrets, so a secret cannot gate the matrix.

Applies to: `.github/workflows/real-vps-deploy.yml`, `tests/unit/test_real_vps_deploy_status.py`.

#### The release job downloads runner artifacts without `merge-multiple`

The release job downloads each runner's artifact into its own directory, then requires four byte-identical copies of the wheel and the source archive before it assembles `dist/`. `merge-multiple` puts all artifacts in one directory, so one runner's package would silently overwrite another package with the same file name, and the comparison would see one copy.

Applies to: `.github/workflows/release-vpnd.yml`, `tests/unit/test_release_chain.py`.

#### The Docker Xray check does not repeat the binary name

The render check runs `docker run ... <image> run -test -config /cfg.json`. The image entrypoint is already `xray`, so a repeated `xray` argument becomes an unknown subcommand.

Applies to: `scripts/check-templates-render.py` (`XRAY_IMAGE`), `tests/unit/test_render_check_xray_docker.py`.

#### Private-key fixtures build the PEM header from parts

Fixtures that need a PEM private-key header concatenate it from fragments. A literal `BEGIN ... PRIVATE KEY` header makes gitleaks flag the test file. This is the gitleaks counterpart of the placeholder rule in [ADR 0029](0029-unit-test-contract-decisions.md).

Applies to: `tests/unit/test_operator_maintenance.py` (`test_kit_refuses_any_plaintext_private_key`).

### Probes, sentinels and live lanes

#### A refused port stays bound and never listens

Tests that need a refused SOCKS endpoint keep a socket bound to the port for the whole test and never call `listen()`. They do not find a free port and close it. A bound socket that does not listen refuses connections and still owns the port, so a parallel xdist worker cannot take the port between port discovery and the curl connection attempt.

Applies to: `tests/unit/test_probe_matrix_driver.py`, `tests/unit/test_probe_payload_throttle.py` (`test_failed_socks_never_falls_back`).

#### Probes resolve names at the SOCKS endpoint

The payload throttle probe sends the target as a domain name: SOCKS5 CONNECT with address type `0x03` on the raw socket, and `--socks5-hostname` for curl. Name resolution stays on the tunnel side. A local DNS lookup could leak the name or diverge from the tunnelled path. The SOCKS fixture asserts the request header bytes `05 01 00 03`.

Applies to: `scripts/payload_probe_content.py`, `tests/unit/test_probe_payload_throttle.py`.

#### The canary capacity test keeps every held upload active

The capacity test holds one upload on every worker and trickles bytes on each held connection, so only the canary's total deadline can end the incomplete bodies. The canary's socket idle timeout and its total deadline are both 10 seconds. Without active writes the idle timeout could close the connections, and the test would pass without exercising the total deadline.

Applies to: `scripts/serve-payload-probe.py` (`Handler`), `tests/unit/test_probe_payload_throttle.py` (`test_canary_capacity_refuses_extra_connection_and_recovers_after_deadlines`).

#### `stall_bytes` is exact only for silence and FIN

The connection-reuse stall test asserts the exact `stall_bytes` count (20000) only for silence and FIN endings. A TCP reset can discard bytes still queued in the client's receive buffer, so the count before an RST is not deterministic.

Applies to: `tests/unit/test_probe_payload_throttle.py`.

#### Sentinel path and owner overrides are library-only

Tests change the AWG toolchain and correction bases, their owner UID and GID, and the namespace resolver root (`AWG_TOOLCHAIN_BASE`, `AWG_CORRECTION_BASE`, `NETNS_RESOLV_ROOT` and the matching UID and GID attributes) by importing the module and setting attributes. The production CLI has no flag or environment variable for them; only the lock path has one (`VPN_LIVENESS_LOCK`). The sentinel runs as root, and these attributes decide which root-owned trees it trusts and writes, so an input must not redirect them. This follows the no-test-switch rule of [ADR 0029](0029-unit-test-contract-decisions.md).

Applies to: `scripts/vpn-protocol-liveness.py`, `tests/unit/test_protocol_liveness_sentinel.py` (`_launch`).

#### The sentinel bulk body stays mode 0600

The bulk request body that the root-run sentinel gives to curl is created with `mkstemp` and keeps its default mode 0600 for every curl call. The body stays private to root and is not readable by other local users.

Applies to: `scripts/vpn-protocol-liveness.py`, `tests/unit/test_protocol_liveness_sentinel.py`.

#### The AWG NAT lane handoff fits its unit deadline

The launcher sets `unit_start_deadline` (1800, or the unit's `TimeoutStartSec`) before it derives `handoff_budget`. The budget is the deadline less the lane phase reserve, a fixed 300-second reserve and the elapsed time, capped at 300. A budget of zero or less fails closed as prerequisite evidence. The acceptance request uses `--valid-seconds 300`, so the request cannot expire while the launcher may still wait.

Reason: a wait that cannot fit the deadline runs into the systemd kill window and produces a killed unit instead of explicit prerequisite evidence.

Applies to: `scripts/run-real-vps-awg-nat-local.sh`, `scripts/systemd/ripdpi-real-vps-awg-nat.service`, `tests/unit/test_real_vps_awg_nat_lane.py`.

#### The native REALITY target test resolves its name through the namespace hosts file

The test writes `/etc/netns/<namespace>/hosts`, so the owned name resolves to the simulated public address only inside the namespace. `ip netns exec` bind-mounts that file over `/etc/hosts` for the processes it starts, and the host's own resolution does not change.

Applies to: `tests/unit/test_reality_target_validation_native.py`.

#### The wait-SSH interruption test uses two time budgets

The test waits up to 20 seconds for the SSH fixture to start, then requires cleanup within three seconds of the interrupt. Setup can use the whole 15-second SSH probe timeout of the readiness controller before it reaches the hanging SSH session, so the start wait must be longer. The cleanup bound under test stays three seconds.

Applies to: `scripts/bootstrap_readiness.py`, `tests/unit/test_render_inventory.py` (`test_wait_interruption_kills_only_its_ssh_process_group`).

### Provider roots and the listener contract

#### The provider lifecycle harness admits only tracked files and an allowlisted environment

- `tofu` runs with only `PATH`, `HOME`, `TMPDIR` and `TF_PLUGIN_CACHE_DIR` from the ambient environment, plus a generated CLI configuration. Inherited provider credentials or OpenTofu switches such as `TF_CLI_ARGS` could cause real API calls or change behaviour.
- The harness copies only the `.tf` files and the lock file that `git ls-files` lists for the provider, plus two named shared files. A copy of the checkout directory would bring private state, `auto.tfvars`, `.terraform` directories and operator configuration.
- When `terraform/providers/<name>/.terraform-env/.validation/providers` exists, the generated CLI configuration uses it as a `filesystem_mirror`. `make tf-test` has already installed the pinned providers there. The copied lock hashes stay enforced, and ambient CLI credentials or configuration are never loaded.

Applies to: `tests/unit/test_provider_bootstrap_lifecycle.py` (`execute`, `configuration`).

#### An admin public key with a trailing newline is the same key

`admin_ssh_public_keys` accepts a key with a trailing newline and treats it as the registered key: the provider roots compare and validate keys after `trimspace`. OpenTofu `file()` keeps the final newline of a conventional public-key file, so operator inputs read with `file()` carry it. The test requires a no-op plan for both the server and the key resource.

Applies to: `terraform/providers/*/variables.tf`, `terraform/providers/*/main.tf`, `tests/unit/test_provider_bootstrap_lifecycle.py`.

#### The legacy migration test reuses `errored_test.tfstate`

The test seeds state with a generated `legacy.tftest.hcl` and expects `errored_test.tfstate` after the run. The legacy server resource has `prevent_destroy`, so the OpenTofu test teardown cannot destroy the mock deployment and writes that file. The test then pushes it as the recovered state.

Applies to: `tests/fixtures/provider-bootstrap-lifecycle/`, `tests/unit/test_provider_bootstrap_lifecycle.py` (`recover_snapshot`).

#### A historical Scaleway server without a root volume is refused, not replaced

A full plan on a recovered state copy must keep every managed server. The historical Scaleway resource had no explicit `root_volume`, so the transition to the current block forces a replacement. `prevent_destroy` refuses that plan. The test expects the refusal for Scaleway and an in-place plan for the other providers.

Applies to: `terraform/providers/scaleway/main.tf` (`scaleway_instance_server.vpn`), `tests/unit/test_provider_bootstrap_lifecycle.py`.

#### The fixed legacy listeners are identical in every provider root

`legacy_public_listeners` in all four provider roots holds the same fixed, rotation-sensitive entries: `xray` TCP/443, `public-site-http` TCP/80 and `hysteria` UDP/443. A port rotation changes all four roots together. The nginx-xhttp port is a variable and is compared with the Ansible value instead: `nginx_xhttp_public_port` is 8443 in `all.yml` and 443 only in direct-only cohort profiles. No other value is allowed, because it would desync the public listeners of the provider roots from the Ansible runtime.

Applies to: `terraform/providers/*/listeners.tf`, `ansible/group_vars/all.yml`, `ansible/group_vars/vpn-p1-web.yml`, `tests/unit/test_provider_listeners_parity.py`.

### Role templates

#### The probe TLS key is staged through a `no_log` fact

Every probe-matrix-target task that reads the probe TLS key sets `no_log: true` and `diff: false`. The key reaches the shared nginx transaction through a `no_log` `set_fact`, not through `include_role` vars, which carry no `no_log`. `ansible.builtin.assert` tasks are exempt: an assert reports its expression text, not the evaluated value, so it keeps a readable failure message.

Applies to: `ansible/roles/probe-matrix-target/tasks/enable.yml`, `tests/unit/test_probe_matrix_provisioning.py`.

#### Snell and Naive enforce the private-destination deny list

The Snell server route and the Naive forward-proxy ACL each carry the canonical `IPV4_DENY` and `IPV6_DENY` lists as literals. Neither transport egresses through the guarded normalizer. Without their own rules, a recipient credential could reach loopback admin APIs, cloud metadata or the Tailnet. The test compares the rendered lists with `scripts/transport_destination_policy.py`.

A static list cannot name the node's own public addresses, and the host input chain accepts everything that arrives on `lo`, which is where the kernel delivers a locally originated connection to a local address. A recipient credential could therefore reach sshd and other listeners that the firewall hides from the internet, with the node as the apparent source. The guarded normalizer path closes this with per-UID kernel rules; Snell and Naive have no UID in that policy. Each unit therefore replaces its own `inet` table in one nft transaction before the service starts, as a privileged `ExecStartPre`, and the start fails when the table cannot be loaded. The table drops every connection that the service identity originates to a local address other than loopback, except to a port in the public listener contract. Those ports are open to the internet already, so the path reaches nothing that the internet cannot reach, apart from any source-based policy on such a port, because the node is the apparent source. Same-node fetches such as the Snell measurement control endpoint keep working. The `cdn-front` listener is left out because the firewall admits it only from the CDN ranges. The rules match `ct direction original`, so replies from the service's own listener to a client on a local address still pass. Loopback stays open at this layer because the Caddy reload path and the local resolver use it; the static lists deny loopback for recipient destinations. A unit that is rendered without a listener contract admits no own-address port. The test pins the rules in both unit templates, and both role Molecule scenarios check, as the service identity, that a hidden own-address port is refused and that loopback stays open.

Applies to: `ansible/roles/snell/templates/config.json.j2`, `ansible/roles/snell/templates/snell.service.j2`, `ansible/roles/naive/templates/caddy.json.j2`, `ansible/roles/naive/templates/caddy-naive.service.j2`, `scripts/transport_destination_policy.py`, `tests/unit/test_proxy_credential_serialization.py`.

#### Hysteria config scalars render through `to_json`

Scalar strings in the Hysteria YAML configuration, including the masquerade URL and directory, render JSON-quoted with `to_json`. An unquoted value with a `#` or another YAML-significant character would break the YAML structure.

Applies to: `ansible/roles/hysteria/templates/config.yaml.j2`, `tests/unit/test_public_site_contract.py`.

### Public site generator

#### The publication schedule output is pinned

For the seed of the fixture identity (`tests/fixtures/public-site-identity/identity.yml`), start date 2026-03-02, a 9-day cadence and 40 generations, the first four publication times are the fixed timestamps 1772421049, 1773108017, 1774179362 and 1774987726. A change to the scheduling algorithm would move the dates of articles that a site has already published, which observers of the site can see. [The public site how-to](../how-to/public-site.md) gives the same rule for the operator inputs.

Applies to: `scripts/public_site.py` (`schedule`), `tests/unit/test_public_site_bundle.py`.

#### The uniqueness limit is calibrated on both sides

The check compares 8-word shingles (`SHINGLE_WORDS`) and refuses a page whose containment in the bundled site, the repository's own nginx-xhttp public site, is above 0.10 (`SIMILARITY_LIMIT`). Measured on 2026-11-20: the independent fixture shares no 8-word sequence with the bundled site (containment 0.0), and a copy of the bundled site that rewrites one paragraph on each page still has containment above 0.7. The limit separates copies from independent content with a wide margin.

Applies to: `scripts/public_site.py`, `tests/unit/test_public_site_bundle.py`.

## Consequences

A change to this code or these tests must keep each property above. The production properties are the hidden precondition message, the nonzero relay series budget, the canary refresh bound, the family-free topology, the exact owner alert field set, exact-node alias parsing, the ops receipt re-run rule, full PR history, the placeholder scan scope, the variable-gated matrix, separate release artifacts, tunnel-side name resolution, root-only sentinel inputs, the AWG lane handoff budget, newline-tolerant admin keys, `prevent_destroy` on historical servers, listener parity, the `no_log` key staging, the transport deny lists, quoted Hysteria scalars, the pinned schedule and the calibrated uniqueness limit. A test that pins one of them is often its only guard.

If a change ignores these decisions, the failures are quiet. A zero series budget removes the relay limit. A slow canary makes the pipeline monitor miss heartbeats. A case-variant alert field lets an owner post fleet alerts through the drill check. A re-run replaces a failed mutation receipt and hides partial live state. A newline alias passes the play guard. A locally resolved probe name leaks outside the tunnel. A key passed as `include_role` vars reaches Ansible output. A Snell or Naive credential reaches loopback services or cloud metadata. An algorithm change moves published article dates. On the test side, a fixture that changes its own boundary (port, `fstat`, ancestry, deadline) passes for the wrong reason or fails for a platform reason.

## Alternatives considered

- A protobuf or Snappy library for the Remote Write fixture: rejected, because the hand encoding matches the pinned receiver without a test dependency.
- Finding a free port and closing it for a refused endpoint: rejected, because a parallel worker can take the port before curl connects.
- A repository secret to gate the Ubuntu matrix: rejected, because secrets are not available during matrix expansion.
- `merge-multiple` in the release download: rejected, because one runner's package could overwrite another.
- Passing the probe TLS key as `include_role` vars: rejected, because those vars carry no `no_log`.
- Regenerating the staging acceptance traces from the current executor: rejected, because the traces must stay an independent reference.

The comments recorded no other alternatives.

# 0031 — Unit test policy, runtime contract and fixture decisions

> **Status:** Current · **Type:** decision · **Tier:** —

Status: Accepted — 2026-12-04

## Context

This record covers the pytest suites in `tests/unit/` from `test_repository_identifier_policy.py` to `test_split_hop_retirement_native.py`, and the production code that those tests pin: the repository identifier policy, the CI required gate and runner policy, Hysteria Realm, Naive, the secrets checkers, Snell, the shared runtime release and revocation transactions, the self-steal target and the split-hop roles. Some of their non-obvious choices were recorded only as source comments. The comment ban removed those comments. This record keeps the decisions that no other document holds. It continues [ADR 0028](0028-unit-test-harness-decisions.md), which sets the general rule for portable tests and native lanes, and [ADR 0029](0029-unit-test-contract-decisions.md). Decisions that already exist in [the scripts design notes](../../scripts/DESIGN-NOTES.md), [the subscription plane reference](../reference/subscription-plane.md), [the runtime release notes](../../ansible/roles/runtime-release/CLAUDE.md), [the Naive notes](../../ansible/roles/naive/CLAUDE.md), [the observability agent notes](../../ansible/roles/observability_agent/CLAUDE.md), [the observability control plane notes](../../ansible/roles/observability_control_plane/CLAUDE.md), [the self-steal notes](../../ansible/roles/reality-self-steal/CLAUDE.md), [the split-hop ingress notes](../../ansible/roles/split-hop-ingress/CLAUDE.md) or [the split-hop egress notes](../../ansible/roles/split-hop-egress/CLAUDE.md), or in the role and script records [ADR 0010](0010-baseline-firewall-and-edge-role-decisions.md), [ADR 0014](0014-release-helper-decisions.md), [ADR 0015](0015-split-hop-snell-and-subscription-host-decisions.md), [ADR 0018](0018-operator-script-and-ci-controller-decisions.md), [ADR 0020](0020-operator-script-safety-decisions.md) and [ADR 0025](0025-operator-script-decisions.md) are not repeated here.

## Decision

### Repository identifier policy

#### Public address literals fail closed outside an allowlist

Every globally routable IP literal in a tracked file fails the identifier policy unless `ALLOWED_PUBLIC_ADDRESSES` lists it. The allowlist holds only public resolvers, public service or placeholder values, boundary-test neighbours of reserved ranges and version numbers that look like addresses. Authors use a documentation range or `<redacted-address>` instead. A node address once reached the public Git history through a verification note. Node addresses identify the operator and burn the node, so the scan refuses any unknown public literal.

Applies to: `tests/unit/test_repository_identifier_policy.py` (`ALLOWED_PUBLIC_ADDRESSES`).

#### Quoted GeoIP country codes are data, not labels

The label scan removes the quoted (optionally bytes-prefixed) GeoIP country code string that `GEOIP_CODE` matches before it looks for geographic labels. Routing and geodata code compare against that string as classifier data. The label ban targets the names of cohorts, profiles and files, and prose. A ban on the quoted code would break legitimate classifier inputs, while the same code unquoted in prose still fails the scan.

Applies to: `tests/unit/test_repository_identifier_policy.py` (`GEOIP_CODE`, `_label_offences`).

### CI workflows

#### The required-gate model receives only the declared `needs` results

The aggregate gate test builds the `NEEDS` input only from the jobs in the `required` job's `needs` list. GitHub Actions gives the aggregate job a `needs` context with only its declared dependencies. An earlier model passed every job result. A protective workflow that was missing from `needs` then disappeared from the real gate without a test failure, and a failing protective workflow could merge.

Applies to: `tests/unit/test_required_protective_workflows.py` (`_run_gate`), `.github/workflows/ci.yml`.

#### Matrix runners must be literal hosted labels

A job with `runs-on: ${{ matrix.runner }}` passes the runner policy only when the file lists literal runner values and every value is a GitHub-hosted label. A runner value from a variable, a workflow input, a job output or a computed matrix can select a self-hosted runner at run time and bypass the hosted-runner-only policy.

Applies to: `tests/unit/test_required_protective_workflows.py` (`_self_hosted_offenders`).

#### `SNELL_NATIVE_BINARY` names an admitted binary

When `SNELL_NATIVE_BINARY` is set, the Snell native fixture uses that binary after a version check, and the protocol tests still run it. Required CI sets the variable only after `setup-disposable-ci` admits the exact release archive checksum, so the fixture does not repeat the download and digest check.

Applies to: `tests/unit/test_snell_native.py` (`snell_binary`), `.github/workflows/ci.yml`.

### Production contracts pinned by these tests

#### A complete `hysteria_realm` override keeps its `share_hysteria_tls` value

When a caller passes a complete `hysteria_realm` dictionary, the role uses its explicit `share_hysteria_tls` value. The value derived from `vpn.enable_hysteria` applies only when the key is absent. Existing callers supply the full role default dictionary with an explicit value, and the derived default must not change that contract.

Applies to: `ansible/roles/hysteria-realm/defaults/main.yml`, `ansible/roles/hysteria-realm/tasks/enable.yml`, `tests/unit/test_runtime_audit_regressions.py`.

#### The node-side AWG rotation script may import `opslib`

`scripts/real-vps-awg-nat-rotation.py` is not in the set of single-file shipped scripts, and it imports `opslib`. The sentinel hook runs it on the node from the deployed tree (`/opt/ripdpi-real-vps-awg-nat/current/scripts/`), where the full tree, `opslib` included, is present.

Applies to: `scripts/real-vps-awg-nat-rotation.py`, `ansible/roles/real-vps-awg-nat/templates/sentinel-hook.j2`, `tests/unit/test_safe_io.py`.

#### The coverage checker refuses indirect `hostvars` reads

`scripts/check-secrets-coverage.py` accepts a `hostvars[h][...]` read only with a literal key from `HOSTVARS_NON_SECRET_KEYS`. It flags any other key, a computed key and attribute access. Each of these can read another host's secret and bypass the example-file coverage check.

Applies to: `scripts/check-secrets-coverage.py`, `tests/unit/test_secrets_coverage.py`.

#### Snell refuses loopback and private recipients

The last rule of the Snell server route rejects loopback, private, link-local and other special ranges. Snell egresses directly from the node. Without this rule an authenticated device could reach node loopback services such as the Xray stats API, which has no authentication.

Applies to: `ansible/roles/snell/templates/config.json.j2`, `tests/unit/test_snell_native.py` (`test_real_snell_refuses_loopback_recipients`).

#### A self-steal disable adopts the empty runtime without its absence receipt

When the desired absence files and the release files are gone and the absence receipt is missing or stale, a published disable request still adopts the empty active runtime and retires the listener. Absence files can disappear before activation and leave only cached TLS material. The transaction must still converge.

Applies to: `tests/unit/test_self_steal_transaction_native.py`.

### Runtime release and revocation

#### Activation re-evaluates stale preparation under the host lock

The concurrent activation test lets two controllers pass a barrier with `requires_artifact=True` from preparation before either takes the host-local activation lock. After the first controller activates, the preparation of the second is out of date. The helper must evaluate the state again under the lock and must not act on the preparation result.

Applies to: `tests/unit/test_runtime_release_contract.py`.

#### Revocation restore stays refused after quiesce, and `finish` is idempotent

- The outer rescue stops the service before it requests restore. The restore still fails with `revocation-rollback-forbidden`, and the revoked generation stays out.
- `finish` is idempotent. When the caller loses the acknowledgement and retries, the second `finish` is a no-op.

Applies to: `ansible/roles/runtime-release/files/transport_runtime_outer.py`, `tests/unit/test_runtime_revocation.py`.

### Split-hop roles

#### The split-hop ingress interface resolves before AWG uplink admission

`Resolve the split-hop ingress interface from the role defaults` runs before `Admit AmneziaWG dual-stack forwarding prerequisites before mutation`. The firewall loads those defaults itself when the play did not import `split-hop-ingress` ([ADR 0010](0010-baseline-firewall-and-edge-role-decisions.md)). The AWG uplink admission refuses an uplink name equal to `split_hop_ingress.wg_interface` and reads it with `default({})`. If the admission ran first on a play without the ingress role, it would compare against an empty name and could admit the split-hop tunnel as the AWG uplink.

Applies to: `ansible/roles/firewall/tasks/main.yml`, `ansible/roles/firewall/tasks/awg-uplink.yml`, `tests/unit/test_split_hop_family_egress.py`.

#### Owned IPv6 flows that existed before the policy are fenced

An owned IPv6 connection that was established before the ingress policy loads must not send later packets through the previous public path. Conntrack keeps established flows, so the policy fences every original-direction packet, not only new connections.

Applies to: `tests/unit/test_split_hop_native.py`.

### Test harness

#### Portable cases that defer to native lanes

These cases apply the portable-and-native rule of [ADR 0028](0028-unit-test-harness-decisions.md):

- The forwarding-contract test runs the real baseline forwarding tasks but removes the ordered sysctl helper installation and execution tasks. The native sysctl lane covers those tasks.
- The portable runtime transaction test exercises the journal and inode boundary of `transport_runtime_transaction`. The isolated native rollback lane exercises vendor forwarding.
- The observability activation-failure test replaces the outer block to test exception propagation only. Molecule verifies native systemd restoration. The test sets the runtime readiness fact to false, because a stale readiness fact from an earlier run would make a preflight refusal count as restoration.
- The restart-state test covers Xray's exported publication state only. Naive adopts synchronously, and `tests/unit/test_naive_native.py` covers it with its real managed Caddy process.

Applies to: `tests/unit/test_runtime_audit_regressions.py`, `tests/unit/test_runtime_source_consumers.py`.

#### Fixtures replace only what an unprivileged run cannot reach

A fixture changes the smallest set of fields that an unprivileged test cannot run, and keeps every other field of the production code or task:

- The AWG profile fixture patches `parent` and `storage` on the `Transaction` instance and maps the module's canonical path lookup (`node`) to owned files, which it still inspects with the production `node`. The canonical paths are root-owned system locations under `/usr` and `/opt`. Executable admission, hashing, source modes and byte limits run the production code.
- The confined publication test patches only `Transaction.executable`, to admit its private binary paths. Other tests cover the canonical executable names.
- The smoke fixture rewrites `owner: root` and `group: root` on file and copy tasks to the local UID and GID and keeps modes and file operations. It removes `ansible.builtin.setup` from `pre_tasks`, because fact gathering probes `systemctl` on Linux, and keeps the environment guard. The fixture never requests sudo.
- The egress policy fixture removes only `owner` and `group` from the copied template task and points its `src` at the role's own template. The live task writes the file as root.

Applies to: `tests/unit/test_runtime_awg_profile.py`, `tests/unit/test_smoke_test_cleanup.py`, `tests/unit/test_split_hop_egress_policy.py`.

#### Tests render the real role contract

- The smoke curl test keeps the role's curl options and renders the real Snell expression. It changes only the SOCKS endpoints on ports 31080 and 31081 and the target. A hand-written command would miss regressions in the role's curl invocation.
- The Snell reuse test renders `ansible/roles/snell/templates/smoke-client.json.j2`, selects the tested variant and points its TCP transport at the counting relay. A hand-built client would miss regressions in the role's client contract.
- The Snell reuse fixture removes the server route, whose last rule rejects loopback, so that a loopback echo can answer. `test_real_snell_refuses_loopback_recipients` keeps the coverage of the recipient policy.

Applies to: `tests/unit/test_smoke_test_cleanup.py`, `tests/unit/test_snell_native.py`.

#### Fault and race fixtures reproduce the real order of events

- The `killpg` fault test writes `fault-helper.py` as the real helper source plus an `os.killpg` wrapper that raises `EPERM` for an exiting empty group, and runs it under the isolated private supervisor. The fault must occur inside the supervisor process, and the copy command and transaction stay real.
- The smoke cleanup clock (`ReadyClock`) returns 0 until the child's readiness record exists and 2 after it. Only the runner's deadline expires, and it expires after the real child started, so the test proves that cleanup reaps a live child.
- The closed proxy port is a socket bound to `127.0.0.1:0` without `listen()`. The bound socket reserves the port against other processes, and connections to it are refused.
- The malformed collector contract case passes `collector_ingress=False`. The fixture treats a missing (`None`) value as disabled, which is valid, so `None` cannot reach the fail-closed path.

Applies to: `tests/unit/test_runtime_build_receipt.py`, `tests/unit/test_smoke_test_cleanup.py`, `tests/unit/test_security_verify_listeners.py`.

#### Snell native readiness and success use evidence that does not disturb the test

- The engine closes its own port reservations immediately before it starts the runtime. The runtime cannot adopt pre-bound sockets. The gap stays short, and a foreign process that binds a port inside it makes the runtime's own bind fail, so the test cannot talk to a foreign listener.
- Startup readiness comes from a bounded private log, read for up to 5 seconds. The fixture makes no probe connections, because extra connections would change the connection-reuse counts that later assertions check.
- A Snell tunnel succeeds only when the application payload bytes return. The mixed inbound can send a SOCKS success reply before upstream authentication completes, so that reply proves nothing.

Applies to: `tests/unit/test_snell_native.py`.

#### Native labs change only state that they own

- The native split-hop tests create and change only their own network namespaces and links. They run as root on a shared runner, and a change to the host namespace breaks the runner.
- The native restricted-SSH test creates `/run/sshd` with mode 0755 when it is absent and removes it afterwards. On a fresh runner the system SSH service may not have started, and `sshd` refuses to start without its privilege-separation directory.
- The split-hop lab sets `tmp_path` to 0777 and its `/tmp/pytest` parents to 0755. The listeners run as the unprivileged UID 65532 and write only their private evidence files.
- The namespace listener wait polls 1500 times at 0.02 seconds (about 30 seconds). Interpreter start-up in a fresh namespace can take seconds on a loaded runner.
- The lab replays unit commands with a `-` prefix as `<command> || true`, because systemd ignores the failure of such a command.

Applies to: `tests/unit/test_split_hop_native.py`, `tests/unit/test_restricted_ssh_native.py`.

#### The native split-hop lab mirrors production and makes leaks visible

- The lab loads the ingress policy together with the firewall's shared guard. Both boundaries exist together on a node, and the canonical IPv4 chain must also permit the final marked route while the tunnel is up.
- Node A runs with `net.ipv4.conf.all.rp_filter=1`, as the baseline role enforces, and the tunnel must work under it.
- The direct uplink peer holds the recipient address on loopback. A leak through the uplink then succeeds and the test observes it, instead of failing silently.

Applies to: `tests/unit/test_split_hop_native.py`.

#### Fixture paths stay valid on macOS

- The resolver fixture creates its root under `/tmp` with a short prefix instead of `tmp_path`. The production receipt has a bounded size, and the long default macOS temporary paths would use up that bound.
- The release contract fixture changes the group of `trusted_root` to `os.getgid()` and sets mode 0700 before it creates descendants. On macOS a new directory takes the group of its parent, which fails the helper's storage-ancestor ownership check. This is the same platform rule as the SSH fixture in [ADR 0028](0028-unit-test-harness-decisions.md).
- The release contract helper computes `install_root` and `public_link` with `os.path.abspath`, not `Path.resolve`. After the first activation the public link is a symlink into `install_root`. A resolved path points at the release target instead of the link.

Applies to: `tests/unit/test_resolver_roundtrip.py`, `tests/unit/test_runtime_release_contract.py`.

## Consequences

A change to the identifier policy keeps the fail-closed address scan and changes the allowlist only for non-node addresses. A change to `ci.yml` or the workflow tests keeps the gate model tied to the declared `needs` list and keeps dynamic runner values out of `runs-on`.

The production contracts above are behaviour, not test detail. If the Snell route loses its reject rule, devices reach node loopback services. If a restore succeeds after quiesce, a revoked generation returns. If a repeated `finish` fails, a lost acknowledgement blocks the transaction. If the interface resolution moves after the AWG uplink admission, a play without the ingress role can admit the split-hop tunnel as the AWG uplink.

The harness decisions keep the tests honest. A fixture that replaces more than the privileged boundary, a hand-written copy of a role command, a readiness probe that adds connections or a fault injected outside the real process makes a test pass without proof of the behaviour. A native lab that touches the host namespace breaks the shared runner.

## Alternatives considered

- Feeding every job result into the gate model was the earlier behaviour. It was rejected because it hid a protective workflow that was missing from the real gate.
- Resolving the fixture paths with `Path.resolve` was rejected because it follows the public link to the release target.
- For the other decisions the removed comments recorded no alternatives.

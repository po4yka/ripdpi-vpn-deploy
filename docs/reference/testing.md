# Testing — what's covered and what isn't

> **Status:** Current · **Type:** reference · **Tier:** — · **Reviewed:** 2026-11-03

The repo's defense-in-depth philosophy applies to its own correctness: every config, role, and script is checked at multiple layers before it can hit a real VPS. This doc enumerates each layer and where coverage gaps exist (with explicit reasons).

The [canonical first-time setup](../../CONTRIBUTING.md#first-time-setup) lists the complete local-gate installation inputs and the supported Ubuntu reference recipe, including tools outside `mise.toml` and the Python locks.

Bootstrap-wait regressions require GNU `timeout` on the local test PATH. They execute the real remote command under an isolated SSH transport fixture; the production target uses its existing coreutils `timeout`, and the controller uses Python's standard library for local SSH deadlines.

`make test-topology-authenticated-probes` requires an owned isolated Linux root/systemd/TUN runner. It executes real TLS/authentication failures, every XHTTP frontend and backend outage, pinned AWG warm runtime/unit adoption and encrypted two-instance AWG traffic/revocation. Portable watchdog/smoke suites separately exercise ownership, bounded lifecycle and exact recovery attribution. No mock or selected skip accepts this native target.

## Coverage matrix

PR jobs run according to the dependency selection described below; this table describes their coverage when selected. Main pushes and manual runs execute all CI jobs except the image scan, which only an image input selects. Operator-only and live checks remain separate.

Suite sizes come from test-runner output for the revision being tested. This matrix records coverage and commands rather than manually maintained totals.

| Artifact | Static check | Render check | Functional test (molecule) | Notes |
|---|---|---|---|---|
| **Terraform provider roots** | `tofu fmt -check` + `tofu validate` + `tofu test` (CI) | n/a | n/a | CI matrix runs UpCloud, Hetzner, Vultr, and Scaleway. |
| **Terraform — provider-specific invariants** | `tofu fmt -check` + `tofu validate` + `tofu test` (CI) | n/a | n/a | Native tests cover server/output invariants, honeypot IP allocation, firewall toggles, SSH scoping, XHTTP port behavior, and port validation. |
| **Terraform — inert cascade exception root** | `tofu fmt -check` + `tofu validate` (required CI) | n/a | n/a | Separate local state, no provider resource, normal router has no branch, plan requires a fresh attestation, and apply is unconditionally disabled under implementation-only governance. |
| **cloud-init template** | `cloud-init schema --config-file` (CI) | rendered from the Terraform template with CI stub vars + focused marker contract | n/a | Regression executes the rendered first-boot command and proves a failed SSH reload cannot publish the completion marker. |
| **cloud-final restart acceptance** | `pytest tests/unit/test_cloud_init_restart_acceptance.py` | exact rendered bootstrap source and digest-pinned Debian 13 / Ubuntu 24.04 Dockerfiles | manual `scripts/cloud-init-restart-acceptance.py --source-root … --output … --profile …` | Runs clean and interrupted cases in an isolated Colima profile, requires strict marker/ownership/effective-sshd evidence, and deletes the profile on every exit. A nonzero guest result may retain only a private redacted failure sidecar. Container PID1 restart is not provider reboot or staging proof. |
| **Ansible playbooks** | `ansible-lint` + `ansible-playbook --syntax-check` (CI) | n/a | n/a | site.yml asserts VPN_SECRETS_FILE is set; CI passes the example schema as a stub. |
| **Ansible smoke lifecycle** | ansible-lint | actual source task graph with local executable boundaries | `pytest tests/unit/test_smoke_test_cleanup.py` (not Molecule) | Owned cleanup, retained-claim retries, concurrent invocations, subscription-only gating and client liveness; real-curl dynamic-loopback cases reject inherited NO_PROXY bypass. Linux systemd and deployed transport acceptance remain separate. |
| **Ansible role: baseline** | ansible-lint | render check | **molecule** (debian13 + ubuntu24.04) | tests sshd hardening, sysctl, timesync, IPv4 forwarding gating. |
| **Ansible role: package_updates** | ansible-lint | render check | **molecule** | fleet-baseline unattended security updates; verifies no automatic reboot and `unattended-upgrade -d --dry-run`. |
| **Ansible role: intrusion_prevention** | ansible-lint | render check | **molecule** | opt-in Fail2Ban sshd jail; verifies nftables action config, ignoreip merge with `allowed_ssh_cidrs`, and service health. In `site.yml` it can run before firewall; firewall still owns the durable nftables table and ban sets. |
| **Ansible role: firewall** | ansible-lint | render check | **molecule** | tests nftables.conf parse + presence of expected ports. |
| **Ansible role: network-exposure-gate** | ansible-lint + strict contract validation | reviewed exposure manifest and controller artifact binding | **molecule** | verifies the signed-review gate, no-follow artifact handling, exact host identity, and fail-closed handoff without changing firewall policy. |
| **Ansible role: tailnet-management** | ansible-lint + controller contract tests | exact-source firewall render and signed-package pin checks | **molecule** (converge + idempotence + verify) | Synthetic Tailscale proves stdin/file-only enrollment, exact disabled DNS/routes/SSH/netfilter flags, cleanup and unchanged repeat. Real nftables is preserved. A private mount namespace checks complete cold `sshd -G` and warm `-T` policy parity plus invalid-configuration refusal. Real Tailnet policy, control-plane enrollment, SSH identity, emergency path and VPN traffic remain staging/live gates. |
| **Ansible role: egress-proxy** | ansible-lint | squid.conf and drop-in render snapshots | **molecule** (converge + idempotence + verify) | Debian squid as a CONNECT-only allowlist proxy; verify sends raw requests and asserts 403 for GET, port 80, off-list hosts and IPv4/IPv6 literals (including the address of an allowlisted name), a non-403 answer for allowlisted hosts, a loopback-only listener and the hardened unit properties. Runs from its own playbook; no `site.yml` entry or toggle. |
| **Ansible role: payload_origin** | ansible-lint + input admission and playbook gate tests | site and unit render snapshots | **molecule** (converge + idempotence + verify) | Pinned nginx in front of the loopback payload canary; verify proves the canonical POST round trip byte for byte, identity encoding under `Accept-Encoding: gzip`, 400/403/404/413, the port-80 redirect, a loopback-only unprivileged canary and an unchanged repeat. ACME issuance and public reachability are live gates. Runs from its own playbook; no `site.yml` entry or toggle. |
| **Ansible role: transport-egress** | typed policy, credential, protocol and ownership tests + ansible-lint | native gateway JSON + private units + snapshots | **molecule** + disconnected native namespaces | Real pinned gateways and normalizer exercise lifecycle, resolved names/literals, TCP/UDP and guarded recovery. See [recipient boundary](transport-egress.md); vendor WARP registration and staging/live acceptance remain separate. |
| **Ansible role: xray** | ansible-lint | render check (JSON validity) | **molecule** (converge + idempotence + verify) | Genuine checksum-pinned runtime exercises config, private credentials, generation activation and rollback. Disconnected native tests separately exercise authenticated REALITY and XHTTP recipient forwarding. |
| **PQ-REALITY adoption policy** | `scripts/check-xray-breaking-changes.py` (pre-commit + CI + `make ci-fast`) | every rendered VLESS+REALITY inbound must retain `settings.decryption: "none"` | n/a while phase is HOLD | Unit tests cover single/multi-cohort renders, every violating inbound, selector scope, and fail-closed guard metadata. |
| **Ansible role: nginx-xhttp** | ansible-lint | render check (`nginx -t`) | **molecule** (idempotence + verify) | self-signed cert generated in pre_tasks; verifies no Cloudflare-specific directives leaked into the filtered-path baseline. |
| **Ansible role: cdn-front** | ansible-lint | render check (`nginx -t`) | **molecule** | required CI exercises refresh-service sandbox and nginx integration; opt-in role remains outside the filtered-path baseline. |
| **Ansible role: hysteria** | ansible-lint | render check | **molecule** (converge + idempotence + verify) | Genuine pinned server exercises private credentials, generation activation and rollback; disconnected native tests use its supported real client. Salamander remains disabled by default. |
| **Ansible role: amneziawg** | ansible-lint | render check | **molecule** (default sequence: dependency, syntax, create, prepare, converge, idempotence, verify, destroy) | synthetic local Git inputs compile a C awg fixture; no-TUN tools exercise role-owned builds, receipts, config, systemd lifecycle and idempotence. No upstream build or tunnel proof. |
| **Ansible role: real-vps-awg-nat** | ansible-lint + focused provisioning contracts | render/source-policy checks + immutable offline-build fixtures | **local three-host evidence lane (not Molecule)** | Meaningful convergence requires three separate root/systemd/network namespaces, a physical TUN-capable sentinel, a public echo host, and an AWG/NAT VPS. Unit tests cover fail-closed rendering, transaction recovery, archive safety, and idempotent immutable tool reuse; the recurring Mac-to-sentinel-to-VPS lane is the functional and idempotency proof. A single privileged container cannot validate these trust and routing boundaries. |
| **Ansible role: monitoring** | ansible-lint | render check | **molecule** | verifies node_exporter + journald + logrotate. |
| **Ansible role: observability_agent** | ansible-lint + focused privacy/adapter contracts | native vmagent parser + snapshots | **molecule** (default + required `enabled`) | Default-off pinned vmagent sender; enabled scenarios exercise mTLS remote-write, byte-bounded persistence, clean/abrupt restart with historical-sample delivery, queue loss accounting, resource ceilings and idempotence. Live fleet rollout remains a separate acceptance gate. |
| **Ansible role: observability_control_plane** | ansible-lint + receiver/generation and disk-guard contracts | render check + snapshots | **molecule** (default + required `enabled`) | Co-hosted default-off mTLS receiver; private IP-SAN ingress uses its own bounded nginx master. Enabled coverage includes method/body/CN policy, loopback-only Prometheus, immutable generations, capacity refusal, rollback and VPN listener preservation. Runtime and live fleet acceptance remain separate. |
| **Ansible role: observability_kuma** | focused push freshness, authority, privacy and role contracts + ansible-lint | render check + snapshots | Default **molecule** plus pinned-image push/timing/encrypted-restore runtime in native CI for production backup interruption/disable recovery; explicit pinned Docker runtime harness under `molecule/runtime/`; enabled role convergence is a separate gate | Actual upstream Push API timing, supported authenticated setup, restart and encrypted isolated restore; fake Telegram endpoints never establish human delivery. See `docs/reference/observability-operations.md` for the private host admission gate. |
| **Ansible role: observability_deadman** | focused pulse, replay, state, delivery and privacy tests | JSON render + systemd templates | **molecule** (default + required `enabled`) | Default-off refusal and enabled generation/idempotence/removal scenarios; secondary Telegram delivery and staged rollback still require live acceptance. |
| **Ansible role: watchdog** | ansible-lint + `bash -n` (verify play) | render check | **molecule** + idempotence | verifies probe script syntax + env file perms + topic rendering. |
| **Ansible role: backup** | ansible-lint | render check + focused contract tests | **molecule** | exercises local and rclone-backed snapshots, real isolated restores, live-file non-mutation, cleanup, timer enable/disable, and remote failure without local fallback or marker replacement. |
| **Ansible role: subscription-host** | ansible-lint | render check (`nginx -t`) | **molecule** + idempotence | verifies revoked-tokens map + rate-limit zone + payload dir perms. |
| **Ansible role: geodata** | ansible-lint | render check | **molecule** (default sequence: dependency, syntax, create, prepare, converge, verify, destroy) | real downloader and sandboxed refresh service use pinned local fixture sources; upstream availability and an active Xray daemon remain live checks. |
| **Ansible role: public-site** | ansible-lint + publisher tests (`test_public_site_publisher.py`) | render check | **molecule** (converge + idempotence + verify) | bundle built from the repository fixture on the controller; the installed publisher runs in its systemd sandbox and file ownership is checked as nginx's group. Clock-dependent selection is a unit test; the vhost that serves the tree is covered by the nginx-xhttp and reality-self-steal scenarios. |
| **Ansible role: naive** | ansible-lint | native JSON syntax and exact pinned Caddy composite | **molecule** (default sequence: dependency, syntax, create, prepare, converge, side_effect, verify, destroy) | exact composite is built for hosted role/native lanes; synthetic PKI exercises real configuration, authentication, independent revocation, unchanged retry adoption and malformed candidate refusal. Local Molecule requires the matching Linux `NAIVE_NATIVE_BINARY` artifact. |
| **Ansible role: honeypot** | ansible-lint | render check + focused retention/dual-stack contracts | **molecule** + idempotence | verifies service active, separate IPv4/IPv6 listeners, script installed, timer active, and threshold-triggered rotation recreates a writable bounded log. |
| **Ansible role: policy-ratelimit** | ansible-lint | render check | **molecule** + idempotence | verifies daemon script + systemd unit + active state. nftables `policy_offenders` set is exercised in the full-stack scenario. **Decision-core logic** (token coupling, RFC1918 exemption, ban thresholds, dead-contract gauge) is unit-tested against golden Xray v26.3.27 log fixtures in `tests/unit/test_policy_ratelimit.py` — including the assertion that external REALITY probes (error.log) are never bannable. See `ansible/roles/policy-ratelimit/README.md`. |
| **Ansible role: warp-outbound** | ansible-lint | render check | **molecule** (default sequence: dependency, syntax, create, prepare, converge, idempotence, verify, destroy) | stateful command fixtures execute actual-role connection/trace failures, warp=off refusal, unchanged idempotence and successful reconvergence; real registration, tunnel egress, and filtered-path reachability remain live checks. |
| **Ansible role: dns-morph-bridge** | ansible-lint | render check | **molecule** (converge + idempotence + verify) | binary install skipped when `binary_url` is a placeholder; verify play checks service unit presence and signing-key file perms. |
| **Ansible role: hysteria-realm** | ansible-lint | render check | **molecule** (converge + idempotence + verify) | sing-box tarball fetch gated on non-placeholder sha256; verify play checks realm-service unit + auth-token file perms. |
| **Ansible role: snell** | ansible-lint | render check + snapshots | **molecule** (converge + idempotence + verify) | RESEARCH-tier staging candidate. Molecule uses an inert executable for lifecycle, permissions and release layout only. Required native-runtime checks use the real pinned engine for all three variants, authentication refusal and connection reuse (`tests/unit/test_snell_native.py`). |
| **Ansible role: liveness-sentinel** | ansible-lint | n/a | **molecule** (converge + idempotence + verify) | RESEARCH-tier. Installs offline fixture archives into the role prefix; verify play checks layout, published `expected_runtime`, digest and version refusal that keep the previous binary, an untouched `/usr/local/bin/xray` link and no listener. The AWG build is skipped there and covered by the installer's tests. |
| **Ansible role: split-hop-egress** | ansible-lint | render check | **molecule** (converge + idempotence + verify) | WireGuard peer config rendered from placeholder keys; verify play checks wg-quick unit and key file perms on Node B. |
| **Ansible role: split-hop-ingress** | ansible-lint | render check | **molecule** (converge + idempotence + verify) | Verifies Node A has no peer endpoint/keepalive and policy routing marks only new original-direction probe runtime flows. |
| **Ansible role: cascade-ingress** | ansible-lint + structural guard tests | render check + classifier/probe socket-process fixtures | **required paired molecule** (`populated` + `forced-empty`) | EXCEPTION-tier and absent from family profiles. Tests cover the domestic/foreign interface-selection mapping, authenticated SOCKS boundary, IP-only handoff, startup/runtime dataset loss, DNS/WARP bypass prevention, authenticated leg/control health transitions, and redacted evidence. Molecule proves the adapter/probe units remain literally disabled; forced-empty must block before any unit, proxy secret, tunnel configuration, or serving state and is required independently from the happy path. |
| **Ansible role: cascade-egress** | ansible-lint + classifier-isolation test | render check | **molecule** (converge + idempotence + verify) | Owns only the private tunnel listener and forwarding scaffold; tests prohibit classifier/geodata knowledge and client-facing behavior. |
| **Ansible role: probe-matrix-target** | ansible-lint | render check | **molecule** (converge + idempotence + verify) | Verifies all five rendered listener configs, systemd hardening directives, and protected Xray, mtg, and TLS key files; service startup remains a live-staging gate. |
| **Ansible role: xray-runtime** | ansible-lint | n/a | covered by Xray and probe-matrix-target scenarios | One pinned installer shared by the family and research Xray services. |
| **Ansible role: runtime-release** | ansible-lint + 81 contract tests | n/a | isolated native root-Ansible acceptance (not Molecule) | Receipt-owned binary and archive staging, exact-pin publication, idempotence, upgrade links, failure cleanup, same-pin controller serialization, and foreign-replacement retention are exercised against the role. Consumer-specific Molecule coverage is added as each runtime migrates. |
| **Ansible role: reality-self-steal** | ansible-lint | render check + focused REALITY policy tests | **molecule** (default sequence: dependency, syntax, create, converge, idempotence, verify, destroy; disabled sequence: dependency, syntax, create, converge, verify, destroy) | Verifies the enabled and disabled configuration boundaries with synthetic local inputs. External target selection and filtered-path acceptance remain live checks. |
| **Ansible role: node_manifest** | ansible-lint | render check + snapshot | n/a | writes deterministic `/var/lib/ripdpi-vpn-deploy/manifest.json`; unit tests assert deployable source provenance, public listeners, and security-control fields stay non-secret and parseable. |
| **Ansible role: security_audit** | ansible-lint | render check and executable audit regressions | n/a | operator-run only through `make security-audit`; executable tests cover supported analyzer arguments, private diagnostics, nonzero/unavailable results and check mode. Live report acceptance remains separate; see [security checks](../how-to/security-checks.md). |
| **Full stack** | ansible-lint | render check | **required hosted CI** runs full-stack sequence: dependency, syntax, create, prepare, converge, idempotence, verify, destroy; full-stack-published sequence: dependency, syntax, create, prepare, converge, idempotence, verify, destroy | Runs the entire `site.yml` end-to-end inside a privileged Debian-13 container with NET_ADMIN; `full-stack-published` remains separately runnable by an operator for published-listener checks. See `ansible/molecule/full-stack/`. |
| **Shell scripts (56)** | `bash -n` syntax + **`shellcheck -s bash -S warning`** (CI) | n/a | n/a | every shell script in `scripts/` runs through shellcheck; the two isolated exception-root boundaries are linted by the exception Terraform CI job. |
| **Fleet status and rotation** | `test_fleet_status.py`, `test_fleet_inspection.py`, `test_fleet_rotation.py` | strict inventory SSH, passive watchdog results, authenticated protocol survivors, exact-plan durable resume and real interruption/locking | offline subprocesses; no live-node acceptance | UDP-only positive evidence, stale/foreign evidence refusal, survivor exclusion, changed-plan and uncertain in-flight refusal. |
| **Python validators** | implicit — they validate everything else | n/a | n/a | |
| **Secrets schema** | **`scripts/check-secrets-coverage.py`** | n/a | n/a | Walks every Jinja2 template, ensures every top-level variable is declared in `secrets/prod.secrets.example.yaml`, `group_vars/all.yml`, or a role's `defaults/main.yml`. |
| **Jinja2 templates (153)** | **`scripts/check-templates-render.py`** | renders all 153 role templates against synthetic + example data | n/a | Catches Jinja syntax errors, JSON-invalid output for `*.json.j2`, nginx parse errors for site configs. |
| **Cohort group_vars** | render check (group_vars/all.yml + cohort file are merged into render env) | n/a | n/a | If a cohort file references a flag the role doesn't accept, render fails. |
| **YAML formatting** | **yamllint** (CI) | n/a | n/a | uses `.yamllint.yml` profile. |
| **GitHub automation security** | **zizmor 1.29.0** (`make zizmor-check` + required CI) | strict offline collection of owned workflows, actions, Dependabot, and pre-commit configuration | executable negative fixtures | The mise pin and checksum-verified CI binary run the same regular-persona gate; missing or mismatched local versions, unsupported output formats, actionable findings, and malformed owned YAML fail closed. The runtime contract also proves vendored nested workflows stay outside the explicit owned-input scope. |
| **Secret leak detection** | **gitleaks** with custom rules (CI + pre-commit) | n/a | n/a | Custom rules: VLESS/Trojan/Hysteria URIs, REALITY priv keys, WG priv keys, age-secret-key, subscription tokens. |
| **Placeholder leak** | **`scripts/pre-commit-placeholder-scan.py`** (pre-commit) | n/a | n/a | Rejects any staged file (outside the schema example + generator scripts) that carries a `REPLACE_WITH_*` token. |
| **Decrypted-secrets audit** | **`scripts/spot-check-secrets.py`** (gating `make deploy`/`verify`) | walks the decrypted YAML | n/a | Placeholder check, H1..H4 type, password length; certificates are `scripts/check-certs.sh`'s, for enabled authorities only. Bypass with `SKIP_PRECHECK=1`. |
| **Cert hygiene** | **`scripts/check-certs.sh`** (gating `make deploy`/`verify`) | openssl-driven | n/a | Effective enabled profile, native SAN matching, validity, trusted chain, server-auth purpose, renewal horizon and public-key match. See `docs/how-to/certificates.md`. |
| **Pinned-binary reproducibility** | **`.github/workflows/reproducible-build.yml`** (CI) | go build + sha256 compare | n/a | Three jobs: security runtimes (hysteria and rclone rebuilt with the patched compiler, hard-fail unless the bytes equal `scripts/security-runtime-artifacts.json`), hysteria (hard-fail unless the published release asset matches that pin), RealiTLScanner (same, against its script pin). Xray has no rebuild job: its upstream builds are not bit-reproducible, so the pinned archive sha256 is its gate. |
| **Real-VPS end-to-end** | **`.github/workflows/real-vps-deploy.yml`** (workflow_dispatch / `ci-real-deploy` label) | provision → site.yml → verify → destroy | n/a | Approximates production deploy as closely as Actions allows. Ephemeral UpCloud VPS per run. Does not currently run smoke-test. See `docs/how-to/ci-real-deploy.md`. |
| **Live deploy freshness** | `real-vps-deploy-freshness.yml` at 07:25 UTC and manual dispatch | executable check in `tests/unit/test_live_deploy_freshness.py` | GitHub API boundary is replaced in unit tests | Fails and keeps one owner issue when the last completed live deploy is more than 10 days old. A run with a skipped deploy step is not evidence. |
| **Real-VPS AWG/NAT data plane** | **`ripdpi-real-vps-awg-nat.timer`** (weekly local systemd; optional manual Actions workflow) | exact-source deploy → physical `amneziawg-go` client → TCP+UDP echo → observed restart → transactional PSK reload + old-key rejection → peer/NAT evidence → teardown | n/a | Dedicated self-hosted sentinel against an owner-controlled VPS. The local executor archives a root-owned exact-SHA checkout and retains redacted manifests without GitHub. The Actions executor is `workflow_dispatch`-only because its private runner is optional. Missing private runner state fails as `INFRA_UNAVAILABLE`; it never skips green. See `docs/how-to/ci-real-vps-awg-nat.md`. |
| **Kill-switch validation** | **`scripts/check-singbox-killswitch.py`** (operator-driven) | static JSON analysis | n/a | Verifies full-device TUN capture without partial selectors, strict routes, non-direct outbound graph and tunneled DNS. Device runtime acceptance remains separate. |
| **Network protocol audit** | Focused pytest and Linux namespace packet tests | real sockets, real certificates, relocated Ansible tasks and rendered NAT policies | `docs/archive/network-protocol-audit-2026-10.md` | Covers the complete confirmed-finding ledger and preserves conditional and live evidence gaps. |
| **sing-box client compatibility** | official sing-box 1.14.3 parser (sha256-pinned in CI) | complete emitted test profile | n/a | Rejects removed DNS/inbound fields and unsupported transports before a profile can ship. |
| **Sentinel profile compatibility** | official sing-box 1.14.3 and Xray 26.10.31 parsers (SHA256-verified assets in CI); REALITY and XHTTP select Xray | canonical emitters plus named-client materialization | `make liveness-profile-check` | Required by `ci-fast`; verifies REALITY/Hysteria2 and XHTTP syntax with real binaries. This is not external traffic or AWG/device acceptance. |
| **vpnd Python CLI** | `make vpnd-lint` (Ruff + mypy) | n/a | `make vpnd-test` (blocking CI on Linux x86_64/arm64 and macOS arm64; a skipped case fails it) | Covers all command/parser, runner, registry, secrets, descriptor/atomic-file, recipient/QR, diagnostics, docs/cache/completions/man-page and matrix lifecycle contracts. Hypothesis preserves properties and explicit regression seeds. |
| **Python outside vpnd** | `make python-lint` (Ruff `F`, `E9`, `PLE`; in `ci-fast`, the always-selected `python validators` CI job and a pre-commit hook) | n/a | n/a | Covers `scripts/`, the Python files and Molecule helpers under `ansible/roles/`, `terraform/shared/` and `tools/`. The rule set holds only error classes: undefined names, unused or redefined imports and variables, syntax errors and Pylint errors. `F541` (an f-string without placeholders) is style and is not checked. Rendered `*.py.j2` templates and type checks are not covered. |
| **vpnd mutation testing (weekly)** | `make vpnd-mutants` (`.github/workflows/mutants.yml`) | real unmutated pytest baseline | full `pyproject.toml` mutation scope | Pinned mutmut 3.8 runs in a disposable tracked working-tree copy with sibling docs, fixtures and scripts; stage new inputs first. The wrapper rejects partial selections. Exit 2 means completed structured results contain survivors; empty, uncovered, interrupted, timed-out or technically failed results fail. Logs/reports are retained per run for 14 days. |
| **vpnd release SBOM** | shared `.github/actions/vpnd-sbom` in required CI and release publication | exact hash-locked Python runtime inventory | pinned CycloneDX generation | Verifies package version, direct pins, runtime components and unchanged `vpnd/requirements.txt` before publishing `dist/sbom.json`. The five runtime packages have reviewed license-file/SPDX and official non-yanked source checks under `make vpnd-dependency-check`. Deployment inventories remain separate under `make emit-sbom`. |
| **Native runtime integration** | required `native-runtime` CI lane in three parallel parts (early AWG/ECH gates with runtime group 1, runtime group 2 with topology probes, XHTTP endpoints and delivery); `make test-native-runtime` in disposable Linux root environment | OpenTofu 1.13.10 FD-backed commands and saved-plan lifecycle | Alertmanager 0.28.1 webhook timeout; supplementary-group metrics reader | `native_runtime` tests; SHA256-verified Alertmanager/amtool; missing tools or UID/GID capabilities fail. No cloud credentials or provider resources. |
| **Complete transport runtime acceptance** | required `transport-runtime-acceptance` CI lane; `make test-transport-runtime-acceptance` in a separate fresh Linux root | canonical Xray/Hysteria adoption, retry, compensation, retirement and operator rollback | actual pinned clients, native parser/admission, HTTPS receiver and real publisher SIGKILL | Every complete scenario executes; foreign authority and selected skips fail. Together with the existing native lane, covers all native cases. |
| **MTProxy Go helper** | required `go-helper` CI lane; `make test-probe-matrix-mtproto` in `ci-fast` | Go tests with locked module resolution and uncached execution | injected connector; no Telegram traffic | Go 1.27.3, dependency cache keyed by `go.sum`; native helper tests supplement Python driver coverage. |
| **REALITY scanner wrapper** | pytest | installer, CSV filtering, ASN status, top limit, empty-output failure | offline scanner/WHOIS fixtures | Full public TLS scan remains an explicit operator integration (`scripts/scan-reality-targets.sh --seeds <file>`), not automated coverage. No placeholder or unconditional skipped test. |
| **Python tests** | pytest (CI and local; `tests/unit/`) | n/a | n/a | Covers emit-singbox, SOPS round-trip, render-inventory including custom SSH ports, replacement safety, Vultr control-plane preflight and guest IPv4 convergence, rolling OS maintenance and recurring security-update policy, relay/fallback, subscription token revocation lifecycle, client registry refresh/drift contracts, probe-matrix drivers/contracts/provisioning, cascade attestation freshness, tri-state per-connection classification, authenticated per-leg probe state and health freshness, inert Terraform and role/profile guards, in-cohort rule-drift canary classification, Snell refinement classification, singbox kill-switch, policy-ratelimit ban logic, burn-check error metrics, listener-collision guard, node manifest source parity, receipt-owned transactional runtime releases and serialized publication, crash-recoverable source-build write-ahead journals, AmneziaWG check-mode build receipts and arm64 version-floor tracking, recurring real-VPS AWG/NAT source binding, generation transitions, transactional rotation, cleanup, and fail-closed evidence, cloud-init completion and restart acceptance, deployment profiles, strict live-inventory and extra-vars gates, injected-fact removal, watchdog bounded recovery, Xray StatsService and redacted exporter contracts, check-mode-safe service handlers, restricted Tailnet enrollment, fixed controller-loss and reboot recovery acceptance, deploy-controller credential isolation, exact-resource staging cleanup, Molecule dependency-path and driver-pin guards, honeypot log retention, calendar-window metrics, dual-stack binding, public-site behavior, P1 node-local hostname resolution, XHTTP-only backend rendering, REALITY self-steal contracts, repository symlink scanning, and protocol-liveness evaluation, sentinel cleanup, onboarding, and OTP rotation gates. (Shell orchestrator dry-runs migrated to bats — see below.) |
| **Shell-orchestrator bats tests** | `bats tests/bats/` (CI, blocking) | n/a | n/a | Covers `blue-green.sh --dry-run`, `fleet-rotate.sh --dry-run`, `age-recovery-combine.sh` 3-of-5 round-trip, `restore.sh --dry-run` (path-A + path-B including secrets-before-playbook ordering), operator cron rendering, and atomic optional Snell client updates. Uses the same `tests/stubs/bin/` PATH-prepend harness as the Python tests. bats-support v0.3.0 + bats-assert v2.1.0 vendored under `tests/bats/test_helper/`. |
| **Terraform policy (cross-provider, Conftest)** | `.github/workflows/tf-policy.yml` when selected; always on main/manual CI | n/a | n/a | Runs `conftest verify --rego-version v0 -p terraform/policy/` once for Rego syntax/unit-test validation; each provider's native `mock_provider` tests run in the `tf-test` job. Hetzner and Vultr additionally render offline plans with credential-shaped dummy inputs for policy checks; UpCloud and Scaleway retain operator-side plan evaluation. `make tf-policy-verify` for local; pinned Conftest 0.71.1 is mandatory for `make ci-fast` and `make check` (see `mise.toml`). |
| **Daily repository security checks** | `daily-security.yml` at 06:17 UTC and manual dispatch; actionlint + zizmor | executable notifier and workflow contracts in `test_daily_security_checks.py` | GitHub API boundary is replaced in unit tests | Scans locked Python/npm/Go inputs and the existing pinned-image inventory. Tests cover changed/unchanged findings, recovery, missing or invalid reports, stale revisions and attempt-bound evidence. Real Actions artifacts and notification delivery need separate observation; see [security checks](../how-to/security-checks.md). |
| **Container image scanning (Trivy)** | `.github/workflows/image-scan.yml` when an image input changes; every day through `daily-security.yml`; manual dispatch | n/a | n/a | Scans the complete deduplicated set of digest-pinned Molecule images and both observer image architectures; selection never narrows the image inventory. A finding blocks a PR that changes an image input; for unchanged images the daily scan reports it in the owner-assigned issue. Uploads HIGH/CRITICAL SARIF to the Security tab under a digest-free per-image category, so a clean scan of a repinned digest closes the previous digest's alerts. Escalate only with rationale + expiry + owner in `.trivyignore`. |
| **Repo drift (weekly)** | `.github/workflows/drift.yml` | `scripts/drift-since-tag.sh --repo-only` | n/a | Scheduled Monday 12:00 UTC. Lists the commits since the last known-good tag that change `ansible/`, `scripts/`, `requirements.yml` or `terraform/`; documentation and task commits are not drift. Updates a single rolling issue labelled `automation:drift` when drift is detected; silent when clean. Operator-side cron (against live servers) is unchanged and uses the script without `--repo-only`. |
| **Jinja2 snapshot diff (every template)** | `scripts/render-snapshots.py` | golden-file diff | n/a | Fails on any unintended render change. Run `make snapshot-update` after intentional template edits. |

## Test fixtures and stubs

Portable Python shards and standalone REALITY validation share checksum-pinned SOPS/age installation through `.github/actions/install-sops-age`. The real YAML input regression creates and retires a fresh synthetic age authority; it never reads fleet secrets.

All shared test inputs live under `tests/fixtures/` and stub binaries under `tests/stubs/bin/`.

### `tests/fixtures/`

| File | Purpose |
|---|---|
| `secrets-sample.yml` | SOPS-decrypted-shaped YAML with placeholder values; loaded by repository and vpnd pytest suites |
| `secrets-sample.sops.yaml` | Same content age-encrypted to a test-only key (`tests/fixtures/age-test.key`) |
| `tf-output-sample.json` | `tofu output -json` shape; consumed by render-inventory tests |
| `inventory-sample.ini` | Expected output of `render-inventory.sh` for the sample TF output |
| `fleet-plan-sample.yaml` | Input shape for `fleet-rotate.sh --dry-run` tests |
| `age-recovery-shares/` | 5 Shamir shares (3-of-5 threshold) for age-recovery round-trip tests |
| `singbox-killswitch-valid.json` | Valid sing-box bundle for kill-switch positive-case test |
| `xray-access-sample.log` | Real-shaped Xray v26.3.27 access-log lines (benign + blackholed + rejected) for the policy-ratelimit ban-logic test |
| `xray-error-sample.log` | Real-shaped Xray error-log REALITY probe lines (`processed invalid connection`); proves the daemon cannot ban external probers |

### `tests/stubs/bin/`

POSIX shell scripts (shellcheck-clean, ≤30 lines each) that replace real binaries during pytest dry-run tests. Tests prepend `tests/stubs/bin` to `PATH`; each stub echoes its invocation to `$STUB_LOG` so tests can assert exact argument vectors without network or filesystem side-effects.

Stubs provided: `terraform`, `ansible-playbook`, `sops`, `curl`, `gh`, `upcloud`, `hcloud`, `vultr`.

The bats tests under `tests/bats/` use the same `PATH=tests/stubs/bin:$PATH` discipline and call the same fixture files. See `tests/stubs/README.md` for the discipline contract and how to add a new stub.

## Test phases mapped to operator workflow

Backup configuration regressions require a real `restic` executable on `PATH` (validated with 0.16.4 and 0.18.0). CI installs it with the existing unit-test system packages. These tests initialize only private temporary repositories and exercise `--no-cache --no-lock cat config` with valid, wrong-password, and damaged configuration inputs; a missing binary is a failure, not a skip. The separate backup Molecule scenario is required to prove systemd/package behavior on Linux.

## CI dependency selection

`engine-interop.yml` tests the fixed client and Xray revisions in `tools/engine-interop.json`. It runs real TCP, Vision, XUDP and rejection cases, and verifies the actual Prometheus archives for both architectures through the release-input consumer. The CI selector adds it for its affected consumers; it also runs weekly on Monday at 06:23 UTC and supports manual dispatch. This proves the selected engine pair and archive mapping, not installed-device or live-fleet acceptance.

`daily-security.yml` runs at 06:17 UTC each day and supports manual dispatch. It scans locked dependencies and the complete image inventory. Results and scan failures update an owner-assigned issue only when the result changes; complete clean results close it. The current default-branch revision controls that issue. See [security scan operations](../../.github/SECURITY.md#daily-dependency-and-image-checks) for report retention, retry and notification rules. These jobs use no fleet credentials and do not replace `make security-audit` on an authorized host. That host audit records `systemd-analyze security` output, command status and diagnostics privately. The isolation score is not a vulnerability verdict.

`ci.yml` always starts for PRs. A PR runs each native group that its changes require. An unknown path, empty diff or invalid history selects all groups, including all three native groups. A manual run also selects the full graph. The [image scan](#image-scan-selection) has its own rule. A main push whose tree equals the head of its merged, up-to-date PR reuses that PR's successful run: it repeats the common checks and every check that its own diff selects and the PR run did not complete, so merge after the PR run is green. `scripts/select-ci-checks.py` compares the PR base with the checked-out merge commit and follows downstream consumer groups:

| Changed paths | Additional checks beyond the common checks |
|---|---|
| `docs/`, `vpnd/` | Python vpnd tests, Ruff/mypy, installed-package checks, dependency policy and SBOM; packaging includes reviewed tracked Markdown |
| `ansible/`, `images/` | All Ansible/Molecule scenarios and native runtime; image scanning only for an image input |
| `terraform/` | All provider validation/tests/policies, cloud-init and native runtime |
| `secrets/` | Binary pin verification plus Ansible, native and Python vpnd consumers |
| `contract/` | Client contract synchronization plus Ansible, native and Python vpnd consumers |
| `tools/probe-matrix-mtproto/` | Compiled Go helper tests |
| `tests/unit/` | Native runtime tests, alongside the complete common pytest suite |
| `tests/bats/` | Bats tests |
| Agent instructions: `AGENTS.md`/`CLAUDE.md` outside `docs/`, `.agents/`, `.claude/` | None |
| `scripts/` (except `scripts/tests/`) | On a PR, the consumers that the script graph finds: files that name the script or import it, followed through other scripts, Makefile rules and variables, composite actions and reusable workflows. An unknown consumer selects the full graph. The match is textual, so the main push ignores the graph and runs every check that the PR skipped |
| Fixtures, tooling/configuration, CI or any unmapped path | Full graph |

The common checks are gitleaks, actionlint, zizmor, shellcheck, all Python validators and all four pytest groups with their coverage aggregate. Python tests inspect many repository contracts, so they are not selected by test filename. Molecule selection also stays at the complete Ansible group because roles share imports, variables and full-stack interactions. The selector owns the exact path rules.

Manual runs always execute the full graph, and so do main pushes that cannot reuse a PR run. Invalid or missing PR history, a non-ancestor base and an empty diff also select everything. The Git diff covers the whole PR without API file limits, uses NUL delimiters and retains both sides of renames and deleted paths. No workflow-level path filter can suppress the required gate. Each run's summary lists the decisions.

### Image scan selection

A new advisory can fail the scan of an unchanged digest, so only a change that can affect a scanned image selects the scan. These paths are the image inputs:

- `images/`;
- the inventory sources: every `molecule.yml` under `ansible/roles/` and `ansible/molecule/`, and `ansible/roles/observability_kuma/defaults/main.yml`;
- the scan: `.github/workflows/image-scan.yml`, `scripts/list-container-images.py` and `.trivyignore`.

When a PR changes an image input, the scan covers the full inventory and a finding blocks the merge. A PR with invalid or missing history also runs the scan, because its changed paths are unknown. Other PRs, unknown paths, manual `ci.yml` runs and main pushes that cannot reuse a PR run skip the scan. `daily-security.yml` scans the same inventory with the same policy each day and reports findings in the owner-assigned issue. To scan at once, dispatch `image-scan.yml`.

A new push to a PR cancels that PR's running `ci`. Closing or merging the PR cancels it too: `ci-cancel-closed.yml` joins the same concurrency group, which both workflows key by PR number because a merged PR's closed event reports the base branch as its ref. Main runs are not cancelled; each finishes, and only the newest pending main run waits behind it.

`required checks` compares every job result with the successful selector's plan. Only an explicitly unselected job may be skipped; failures, cancellations, unexpected skips and incomplete result maps fail. Keep the workflow jobs, plan and [branch protection](../how-to/branch-protection.md) consistent when adding a check.

### Verify hosted CI for an exact source revision

Use an authenticated `gh` from this repository root. For a merged source revision, this Bash recipe reads the full local `HEAD` SHA, lists only `ci.yml` push runs on `main` for it, and requires an explicitly selected run ID. Do not substitute the newest run or the branch badge. If no run is listed, the revision has no matching CI evidence in this bounded result; do not infer success. The subshell keeps a failed verification from exiting your shell.

```bash
(
  ci_source_sha=$(git rev-parse --verify 'HEAD^{commit}') || exit 1
  gh run list --workflow ci.yml --event push --branch main \
    --commit "$ci_source_sha" --limit 50 \
    --json databaseId,headSha,event,headBranch,status,conclusion,url \
    --jq '.[] | {databaseId,headSha,event,headBranch,status,conclusion,url}' || exit 1
  printf 'Run ID from this list: '
  read -r ci_run_id || exit 1
  case "$ci_run_id" in ''|*[!0-9]*) exit 2 ;; esac
  ci_identity=$(gh run view "$ci_run_id" \
    --json headSha,event,headBranch,workflowName \
    --jq '[.headSha,.event,.headBranch,.workflowName] | join("|")') || exit 1
  if [ "$ci_identity" != "$ci_source_sha|push|main|ci" ]; then
    printf '%s\n' 'Run does not match the exact source SHA, event, branch and CI workflow.' >&2
    exit 1
  fi
  gh run view "$ci_run_id" --json status,conclusion,jobs --jq \
    '{status,conclusion,required:[.jobs[] | select(.name == "required checks") | {status,conclusion}],attention:[.jobs[] | select(.status != "completed" or (.conclusion != "success" and .conclusion != "skipped")) | {name,status,conclusion}]}' || exit 1
  ci_outcome=$(gh run view "$ci_run_id" --json status,conclusion,jobs --jq \
    '[.status,.conclusion,([.jobs[] | select(.name == "required checks")] | if length == 1 then .[0] | [.status,.conclusion] | join("/") else "missing-or-duplicate" end)] | join("|")') || exit 1
  case "$ci_outcome" in
    'completed|success|completed/success') exit 0 ;;
    'completed|failure|'*|'completed|timed_out|'*)
      gh run view "$ci_run_id" --log-failed
      exit 1 ;;
    *) printf '%s\n' 'CI success is not confirmed.' >&2; exit 1 ;;
  esac
)
```

Only `status: completed` with `conclusion: success` and a successful `required checks` job returns exit 0. Pending, queued, in-progress, cancelled, skipped, missing and other conclusions do not. The compact view omits successful jobs and intentionally unselected PR jobs; the required aggregator detects unexpected skips. Failed logs are requested only after a terminal failure or timeout; a pending run may not have logs yet. Separate security workflows and live acceptance retain their own boundaries.

For a PR, use `gh pr view <number> --json headRefOid,headRefName` to identify its current source head, then `gh pr checks <number> --required` for the current required checks. PR checks can use dependency selection and test a merge checkout; they do not establish a full-graph `main` push result. After merge, repeat the recipe at the merged source SHA, which may differ from the PR head.

| Operator step | Tests that protect it |
|---|---|
| `git commit` (local) | pre-commit hooks: gitleaks, tofu fmt, yamllint, **shellcheck**, **secrets-coverage**, **templates-render**, **Xray release/PQ-REALITY guards**, **placeholder-scan** |
| `git push` (PR) | Dependency-selected CI matrix (complete on main pushes and manual runs, except the image scan): tofu fmt+validate (4 providers, the egress-proxy operations root and the inert exception root), tofu test (4 providers and the egress-proxy root), cloud-init schema, ansible-lint + syntax, default Molecule scenarios for `baseline`, `package_updates`, `firewall`, `egress-proxy`, `payload_origin`, `intrusion_prevention`, `network-exposure-gate`, `tailnet-management`, `transport-egress`, `xray`, `hysteria`, `naive`, `nginx-xhttp`, `watchdog`, `monitoring`, `observability_agent`, `observability_control_plane`, `observability_deadman`, `observability_kuma`, `backup`, `subscription-host`, `amneziawg`, `geodata`, `cascade-egress`, `cdn-front`, `warp-outbound`, `hysteria-realm`, `honeypot`, `dns-morph-bridge`, `split-hop-egress`, `snell`, `split-hop-ingress`, `probe-matrix-target`, `policy-ratelimit`, and `reality-self-steal`, `liveness-sentinel`, `public-site`; required hosted full-stack scenarios `full-stack`, `full-stack-published`; non-default scenarios `watchdog/failure`, `observability_agent/enabled`, `observability_control_plane/enabled`, `observability_deadman/enabled`, `cascade-ingress/populated`, `cascade-ingress/forced-empty`, `hysteria-realm/shared-tls`, `cdn-front/cdn-on`, `nginx-xhttp/fallback-on`, and `reality-self-steal/disabled`; shellcheck, secrets-coverage, templates-render, yamllint, gitleaks, strict offline zizmor, `pytest tests/unit/`, Python vpnd tests/lint, installed artifacts on four platforms, dependency policy/SBOM, bats tests, Conftest TF policy, Trivy image scan for image inputs, snapshot diff, and secrets schema. |
| PR labeled `ci-real-deploy` | **real-vps-deploy** workflow: provisions an ephemeral UpCloud VPS, runs site.yml + verify, destroys — closest approximation to production in CI. See `docs/how-to/ci-real-deploy.md`. |
| `make validate` (operator) | tofu fmt + validate + gitleaks + ansible-lint + ansible syntax-check |
| `make ci-fast` (operator) | Portable credential-free CI jobs: actionlint, strict offline zizmor, cloud-init schema, all provider Terraform tests and Conftest policy tests, yamllint, shellcheck, render/schema/unit/bats, Python vpnd lint/tests, package installation/reproducibility and dependency policy. Missing or wrong-version tools fail closed. Mutation testing remains an explicit `make vpnd-mutants` gate. |
| `make check` (operator) | `validate` and `ci-fast` as independent prerequisites (`make -j 4 check` runs them in parallel); the portable suite in `ci-fast` includes the `docs-check` guards, and `validate` and `tf-test` share one Terraform init per provider. The local pre-PR parity gate. Molecule, GitHub-native security services, and credentialed deploy jobs remain explicit or CI-only. |
| `make validate-target` | live probe of REALITY target (TLS / H2 / SAN / uTLS / ASN / template OPSEC) |
| `make monitor-reality-target VANTAGE=<technical-label>` | filtered-vantage active-target path and ASN/prefix signal; unhealthy observations on two consecutive UTC days alert |
| `make plan` | tofu plan (catches infrastructure drift) |
| `make dry-run` / `make deploy` / `make verify` | **pre-deploy-check** runs first: spot-check-secrets + check-certs; `SKIP_PRECHECK=1` skips both, but the strict placeholder check still runs outside `ci-*` environments |
| `make deploy-canary` | same deploy path as `make deploy`, with `ENV=canary` forced by the Makefile wrapper |
| `make deploy` | role handlers run validate-before-restart (Xray, nftables, nginx) |
| `make verify` | post-deploy gates assert services up, listeners present; after `source-drift` passes, records a known-good receipt for each selected node |
| `make tag-known-good` | tags HEAD as `vpn-deploy-known-good-*` when every `vpn` host of each `KNOWN_GOOD_INVENTORIES` file has a receipt for this revision and digest, younger than `KNOWN_GOOD_MAX_AGE_HOURS` |
| `make security-verify` | post-deploy host-hardening gates for SSH, sysctl, firewall egress policy, package updates, Fail2Ban, and manifest presence |
| `make security-audit` | operator-run, non-blocking host reports, including private systemd isolation diagnostics. Runs the entire `vpn` group in `ANSIBLE_INVENTORY`; does not use `ANSIBLE_LIMIT`. Separate from deploy/verify gates and core-manifest publication. See [security checks](../how-to/security-checks.md). |
| `make drift-since-tag` | weekly: diff fleet against the last known-good tag (tofu plan + ansible --check). The CI scheduled variant uses `--repo-only` and runs without SOPS access — see `.github/workflows/drift.yml`. |
| `make source-drift` | fail-closed comparison of both the clean checkout's exact source revision and deployable digest with each selected live node manifest; also runs automatically after `make deploy` and `make verify`. Equal digests with different revisions fail. |
| scheduled daily 06:17 UTC or manual dispatch | **daily-security** scans dependencies and pinned images, retains attempt-bound SARIF and notifies the owner on changed findings or failure. A complete clean run closes the issue. |
| scheduled Monday 08:00 UTC | **mutmut** (`.github/workflows/mutants.yml`) — full baseline and configured mutations; verified survivors create a tracking issue, technical failures fail the workflow |

| scheduled Monday 12:00 UTC | **drift-since-tag --repo-only** (`.github/workflows/drift.yml`) — repository-level drift detection; opens/updates a rolling issue | | scheduled daily 06:41 UTC and PRs touching `ansible/roles/**` | **apt pin drift** (`.github/workflows/apt-pin-drift.yml`, `scripts/check-apt-pin-drift.py`) — fails when an exact apt pin lags the newest noble or trixie update/security version; recorded fixtures in `test_apt_pin_drift.py`, the live archive is read only by the workflow | | scheduled Monday 10:23 UTC | **AmneziaWG arm64 floor watch** (`.github/workflows/amneziawg-arm64-floor.yml`) — flags issue-state or release-note fix claims for physical revalidation; never relaxes guards | | scheduled Monday 09:00 UTC | **Dependabot** (`.github/dependabot.yml`) opens grouped dependency-update PRs for GitHub Actions SHA pins, OpenTofu providers, Python tooling and vpnd runtime, npm task tooling and Go helper modules. | | `make smoke-test` | end-to-end real-traffic dial through every enabled profile | | `make check-killswitch BUNDLE=…` | per-client validation of emitted sing-box bundle (5 rules: auto_route, strict_route, sniff, final ≠ direct, DNS detour ≠ direct, no IPv6-only outbound) |

The repository-safe record of the last observed production deployment is [the deployment snapshot](deployment-status.md). It distinguishes provider-live Terraform refresh, configuration-to-state comparison, Ansible convergence, host verification and authenticated client-path evidence. The current snapshot records hosted Linux CI separately from local Mac tool and environment failures. A successful live deploy does not turn a failed local check into a pass.

## CI runtime limits and superseded runs

Every concrete job in the standard CI graph, including reusable workflows and CodeQL/documentation helpers, has an explicit `timeout-minutes`. Reusable calls keep the limit inside the called job; GitHub does not accept it on a `uses` job. The limits bound running jobs, not time waiting for a runner.

| Work | Limit in minutes |
|---|---:|
| Final CI gate / selector | 3 |
| Gitleaks, actionlint, shellcheck, pytest aggregate, contract sync, image enumeration, CLAUDE coverage | 5 |
| Terraform validation/tests, cloud-init, Bats, Python validators, SBOM and Markdown links | 10 |
| Pytest groups, Ansible lint, Go helper, Terraform policy, image scans | 15 |
| Failure Molecule scenarios, CodeQL | 20 |
| Role Molecule jobs, each running up to four short roles in sequence | 30 |
| Native runtime integration, each of four parts including setup and cleanup | 45 |
| Complete transport runtime acceptance, each consumer group | 40 |
| Full-stack Molecule scenarios | 30 |
| Shared Python vpnd test/lint/package/dependency job | 30 |

The limits leave headroom over five prior full executions: the maximum observed job runtime was 409 seconds for pytest, 389 for failure/full-stack Molecule, 199 for role Molecule and 152 for Rust tests. This small sample includes setup and execution but mostly benefits from warm caches. The larger shared Rust limit accommodated cold cross-builds. This historical sample predates the Python migration and does not establish Python/platform or release-build runtime results. Existing bounded reproducible-build jobs retain their per-component limits of 20, 15 and 5 minutes.

The current native runtime suite completed all 138 tests in about 17 minutes. Setup took up to 3.5 minutes, so a 20-minute job limit cancelled successful test runs. The 30-minute limit covers the complete job. Test selection, per-process deadlines and skip refusal remain unchanged.

`markdown-link-check` uses workflow/event/PR concurrency keys and cancels older runs of that PR. The run-ID fallback keeps scheduled Markdown checks independent. Different workflows and different PRs do not share a key. Main CI and CodeQL retain their existing cancellation policies; the reusable Terraform, image and contract checks are cancelled with their CI caller, without a second concurrency group that could cancel sibling calls. Release, deployment and cleanup cancellation policies remain unchanged. A selected job that times out or is cancelled cannot satisfy the strict CI aggregate.

## Dependency updates

The [daily security workflow](../../.github/SECURITY.md#daily-dependency-and-image-checks) checks new advisories in unchanged inputs. It does not update dependencies, rebuild images or apply host changes. Dependabot updates and operator deployment remain separate operations.

Dependabot is the only dependency-update tool. It opens weekly PRs for the ecosystems it supports, and each PR runs the common checks and affected consumer groups before a human merges. Shared tooling and workflow updates select full CI. Dependabot has no custom version-pin managers, so the binary pins in Ansible role defaults and secrets are manual updates; the table below names each one.

Dependabot config lives at `.github/dependabot.yml`. Key behaviors:

- Every entry runs weekly on Monday 09:00 UTC, waits 7 days after a release (`cooldown.default-days: 7`) and groups all updates of its directory into one PR.
- The `github-actions` entry keeps every Action SHA-pinned and updates the version comment with the SHA.
- Each OpenTofu root with its own `.terraform.lock.hcl` has its own `opentofu` entry. `tests/unit/test_dependabot_cooldown_contract.py` fails when a root has no entry.

| Ecosystem | Dependabot covers? | Where pinned | Refresh cadence |
|---|---|---|---|
| GitHub Actions (SHA pins) | yes | `.github/workflows/*.yml` | weekly, grouped |
| OpenTofu providers | yes | `versions.tf` + `.terraform.lock.hcl` in `terraform/providers/*`, `terraform/ops/*` and `terraform/exception/cascade-ingress` | weekly, grouped per root |
| Python vpnd runtime | yes | `vpnd/pyproject.toml`, `vpnd/requirements.in` + `vpnd/requirements.txt` | weekly; reviewed license/hash policy must remain aligned |
| Python tooling | yes | `requirements.txt` | weekly, grouped |
| Go helper modules | yes | `tools/probe-matrix-mtproto/go.mod` | weekly, grouped |
| Hysteria Realm / Snell sing-box binaries | **no** | `hysteria_realm.version` and `snell.version` in role defaults | manual, after an upstream release; human review required |
| naive Caddy / xcaddy build pins | **no** | `caddy_version` and `xcaddy_version` in `ansible/roles/naive/defaults/main.yml` | manual, after an upstream release; human review required |
| Xray / AmneziaWG binaries | **no** | secrets/example pin and role defaults; Xray CI version/hash in `.github/actions/install-xray/action.yml` | manual, after release-policy and platform validation; Xray follows `docs/reference/xray-release-line.md`, AmneziaWG follows the `amneziawg-arm64-floor.yml` watch workflow |
| Ansible Galaxy collections | **no** | exact versions in `requirements.yml` | `ansible-galaxy-drift.yml` reports drift monthly; manual quarterly review (see below) |
| geodata (geosite/geoip) | n/a | concrete URLs + sha256 values in the deployed vars file | daily systemd timer on the VPS via `geodata` role |

### Manual quarterly Galaxy collection refresh

Dependabot does not support Ansible Galaxy. Once a quarter, run:

```bash
# Inspect current pins
grep -A1 'name:' requirements.yml

# Check upstream for newer versions
# local cache
ansible-galaxy collection list
# or browse https://galaxy.ansible.com/<collection>

# Bump exact pins in requirements.yml; install fresh
rm -rf ~/.ansible/collections
ansible-galaxy collection install -r requirements.yml --force

# Re-run molecule on at least one role
make molecule-test ROLE=baseline

# Commit with: chore(deps): refresh Ansible Galaxy collections
```

Auto-merge is intentionally **not** enabled for any Dependabot PR — every update goes through a human review. Operators who want auto-merge can configure it per-ecosystem in repo Settings.

## Build provenance

The Python release workflow requests Sigstore-signed build provenance for the source and four platform bundle archives through `actions/attest-build-provenance`. The verification binds an archive to the repository workflow and source SHA; standalone wheel integrity is covered by `SHA256SUMS` and the verified bundle manifest.

Verify a downloaded platform bundle:

```bash
gh attestation verify ./vpnd-x86_64-unknown-linux-gnu.tar.gz \
  --owner po4yka --signer-workflow .github/workflows/release-vpnd.yml
```

`scripts/install-vpnd.sh` calls this when `gh` is on PATH and `VPND_SKIP_ATTESTATION` is unset. Missing `gh` retains the existing warning; `VPND_SKIP_ATTESTATION=1` explicitly opts out. The native-executable to Python wheel-bundle installation break and Python 3.12 prerequisite are documented in [vpnd/README.md](../../vpnd/README.md) and [../how-to/release-please.md](../how-to/release-please.md).

`make vpnd-package-check` builds reproducible wheel/source artifacts, installs locked dependency wheels offline into a private environment, validates actual runtime closure and packaged templates/docs/manuals, and exercises failed replacement without changing the previous command. All twenty man pages derive from the twelve-command parser tree. Local artifact success does not establish hosted CI, other-platform execution, mutation results or live deployment.

## External reachability (post-deploy, operator-side)

| Surface | Probe | Vantage | Notes |
|---|---|---|---|
| **TCP/443 (REALITY)** | `make burn-check` direct TCP connection | operator workstation | Exits non-zero when the connection fails. It gives the node address to no other party, so it is the scheduled form. |
| **TCP/443 from named vantage points** | `NODES=… scripts/burn-check.sh --third-party` | the check-host.net vantage points in `NODES` | Manual only: the service keeps the node address and its vantage points connect to the node. Exits non-zero when ≥`FAIL_THRESHOLD` vantages can't connect — the IP-burn signal. |
| **UDP/443 (Hysteria2/QUIC)** | `scripts/burn-check.sh --udp-probe` QUIC Version-Negotiation probe | operator workstation | **Manual only and always non-fatal (WARN).** The packet has one fixed shape, so it is not sent on a schedule. Sends an unauthenticated QUIC long-header packet with a `0x?a?a?a?a` force-VN version, padded to QUIC's 1200-byte minimum; any reply proves UDP/443 was delivered end-to-end. Skips (WARN) when `ENABLE_HYSTERIA=false` or `HYSTERIA_SALAMANDER=true` (obfs makes external blackbox probing impossible). Exports `vpn_burn_udp_reachable`. |

When `NODE_EXPORTER_TEXTFILE_DIR` is set, burn-check refreshes `vpn_burn.prom` on every exit. `vpn_burn_api_error=1` identifies an external API failure and `vpn_burn_run_error=1` identifies a run that ended before a reachability classification. Incomplete runs omit stale per-node and summary reachability series.

**Why on-host UDP checks are insufficient.** Several cloud providers silently drop inbound UDP/443 at the **provider-edge** firewall even when the instance's own `nftables` shows ACCEPT and the listener is bound (`ss -ulnp` correct). The instance kernel cannot see that layer, so a server-side or molecule check can never detect the gap — it must be probed from outside the data center. Diagnostic rule: trust `tcpdump` showing inbound packets, not `nft list` showing ACCEPT. If the burn-check UDP probe gets no reply, `tcpdump -i any udp port 443` on the server disambiguates a provider-edge drop (zero inbound) from server-side silence (packets present). See `docs/reference/provider-notes.md` → "UDP/443 edge reachability".

## Pre-commit hooks

Local pre-commit configuration (`.pre-commit-config.yaml`) catches common issues before CI cycles. Each hook takes seconds; ansible-lint lints the whole `ansible/` tree, so it runs in `make validate` and in the `ansible` CI job whenever Ansible inputs change:

- `spec-drift` — warns, without failing, when a staged file is covered by a spec in `docs/specs/` and none of its specs is staged. The CI selection job runs the same check against the pull request base.
- `terraform_fmt`, `terraform_docs`, `terraform_tflint` via `antonbabenko/pre-commit-terraform` — Terraform formatting, auto-generated per-provider README, and security linting.
- `vpnd-python-lint` (local hook) — Ruff over vpnd source/tests, using the pinned Python tooling.
- `prettier` scoped to JSON files in `tests/fixtures/` and `secrets/schema.json` only — does not touch markdown or vendored package.json files.

Generated `terraform/providers/<name>/README.md` files are committed; the `terraform_docs` hook keeps them in sync on every commit.

## What is intentionally NOT tested

- **Live external network reachability of upstream geodata / Xray / Hysteria binaries.** Test would couple the build to upstream availability. We pin-and-checksum at deploy; CI doesn't re-validate every release.
- **AmneziaWG TUN converge inside Docker.** Requires kernel TUN device + golang build of amneziawg-go. Render check covers template correctness; `awg show` is part of `verify.yml` against a real VPS.
- **NaiveProxy xcaddy build.** Pulls Go modules; flaky in CI. Render check
  + bash-syntax cover the artifact shape; the build runs only on the target VPS during deploy.
- **Cloudflare WARP registration.** Requires a registerable WARP endpoint not available in CI containers. Structure validation only via molecule syntax-only scenario.
- **RealiTLScanner full-scan integration.** Binary required at runtime; coupling CI to upstream build would introduce flakiness. Shellcheck covers the wrapper script shape.
- **`scripts/restore.sh` real mode.** The `--dry-run` mode is covered by `tests/bats/restore_dryrun.bats`. The live restore path (decrypts SOPS secrets, re-provisions real infrastructure) is only safe to exercise against a throwaway VPS; a maintainer TODO covers adding it to the `ci-real-deploy` label workflow.
- **End-to-end traffic against geographic locations** (filtered network, EU, US). Would require live infrastructure with the right BGP. `make burn-check` (operator-side cron) covers only the direct path from the operator workstation post-deploy; the named vantage points and the UDP/443 edge-reachability probe are manual options (see "External reachability" above).
- **Long-running stability** (memory leaks, descriptor exhaustion). Out of scope for unit-level testing; the watchdog role catches it post-deploy.
- **Active-probing simulation** against the deployed REALITY listener. The validator covers the static OPSEC properties; behavior under real probing is observable only against live infrastructure. Note: the `policy-ratelimit` daemon does **not** detect external REALITY probes by design — `xtls/reality`'s `func Server` proxies failed-auth probes to the camouflage `Dest` ("steal-oneself") and surfaces only a returned `fmt.Errorf` logged at `[Info]` to error.log (suppressed at `loglevel: "warning"`), never to the access.log the daemon tails. The daemon rate-limits policy-violating egress (blackholed + VLESS-rejected traffic) instead; `tests/unit/test_policy_ratelimit.py` asserts both the enforceable bans and the prober-invisibility. The role README carries the full ADR (path (b): no nginx-stream front). See `ansible/roles/policy-ratelimit/README.md`.

## Test selection and groups

The checklists for adding a role, template or script live in [CONTRIBUTING.md](../../CONTRIBUTING.md#adding-a-role-template-or-script); the role recipe itself is in [the change recipes](../how-to/change-recipes.md).

### Required test selection

`make test-unit` and the four pytest CI groups select `not native_runtime` from `tests/unit/`. The complementary `native_runtime` tests run as root in two separate disposable Linux environments: `make test-native-runtime` runs the existing integration suite, and `make test-transport-runtime-acceptance` runs every complete consumer transaction scenario in a fresh systemd container on its dedicated runner. The pinned container isolates host firewall topology and runtime authority. Both reject selected skips. Their combined selection covers all native tests; the transaction lab preserves its refusal of foreign runtime authority left by another fixture. Both native lanes are required by `required checks` and deliberately separate from the portable `ci-fast` / `check` bundle: never elevate the full local test suite. For local native verification, provide OpenTofu 1.13.10 on PATH and `ALERTMANAGER_BIN` pointing to Alertmanager 0.28.1 with sibling `amtool` inside a disposable Linux environment, then run `make test-native-runtime` there. Run `make test-transport-runtime-acceptance` in a separate fresh disposable root with `TRANSPORT_NATIVE_ISOLATED=1`, systemd, nftables, iproute2, OpenSSL and curl. The native SSH sentinel also requires a non-root `SUDO_USER` with non-interactive sudo inside that disposable test root and a root-owned mode-0755 `/run/sshd`. For systemd containers, restore shared `/run` propagation after each restart; otherwise per-unit credential paths can disappear from the service namespace. Verify actual read-only credentials and their service-user ACL before the suite. Keep separate roots sequential when they share a host network namespace. The canonical Xray log provisioner also requires root-owned parent directories without group/other write permission. Prepare the owned test image with a trusted `/var/log` (mode `0755`); a group-writable parent must continue to refuse.

`make test-xhttp-delivery-matrix` runs all fourteen native XHTTP cases in an owned isolated Linux root lab with systemd, the repository-pinned Xray/Hysteria engines, nginx, nftables, iproute2 (including tc), OpenSSL, curl and pinned Python dependencies. It covers primary/alternate delivery, TLS/privacy/rollback, three untuned modes and bounded-pool comparisons at 1, 2 and 4 connections. The target fails on selected skips and emits only technical measurements. See [XHTTP delivery profiles](xhttp-delivery-profiles.md) for thresholds.

To inspect the current Python inventory without executing tests:

```bash
mise exec -- python3 -m pytest tests/unit/ --collect-only -q
```

Collection includes both lanes. Add `-m "not native_runtime"` for the portable selection or `-m native_runtime` for the native selection; collection alone does not prove execution or a passing gate.


### Balanced pytest groups

CI uses `pytest-split` with four groups and `least_duration`, assigning the longest measured tests first. The committed `tests/pytest-durations.json.gz` seed comes from a complete Linux CI run. Gzip keeps the complete measured dataset small; each group decompresses it before pytest-split reads it. New tests use the plugin's average duration until the profile is refreshed. Collection order is preserved inside each group. A test stalled for two minutes emits its Python stack; each CI group has a 15-minute deadline. Timeouts fail the required aggregate. Run one group locally with `PYTEST_GROUP=1 make test-unit-shard` (1 through 4); `make test-unit` still executes the complete portable suite. Both targets run pytest-xdist workers with `--dist loadfile`, so each test module stays on one worker. `PYTEST_WORKERS` sets the count (default `auto`, one per CPU); use `PYTEST_WORKERS=0` to run serially when debugging an order or timing problem. With `make -j N check` other targets share the CPU, so on a busy machine also lower `PYTEST_WORKERS`; tests with fixed subprocess deadlines can otherwise time out.

The required `pytest unit tests` status waits for all four groups, then checks that every portable test was selected and finished exactly once. Missing groups, overlaps, inconsistent collections/profiles, incomplete execution, skips and failed tests fail the gate. Native runtime tests retain their separate lane.

After a successful CI run, download its `pytest-durations` artifact to a temporary directory and review the measured JSON. Compress it with `gzip -n -c pytest-durations.json > tests/pytest-durations.json.gz` from the repository root (adjust the source path to the downloaded file), then include the refreshed seed in a normal commit. The aggregate produces this fresh profile only after full coverage passes. `make test-unit-profile` can also regenerate the profile with a complete serial run; use a comparable Linux environment for representative CI timings. Group reports and temporary profiles live in ignored `.pytest-shards/`.

The native role audit lane builds the exact Naive xcaddy/Caddy/forwardproxy composite through `make native-naive-build` before testing its actual parser, TCP listener set, UDP absence and authenticated CONNECT behavior. It also uses real nginx/systemd credential publication, WireGuard namespaces and Unbound; portable template fixtures do not substitute for these runtime gates.

Hysteria ECH/resource acceptance uses `make test-hysteria-ech-runtime` and `make test-hysteria-resource-profiles`: checksum-verified 2.13.0/1.14.3 binaries, owned network namespaces, controlled latency/loss, authenticated TCP/UDP/DNS, two-client transfer measurements, memory/descriptor bounds, required-ECH trust and key failures, client telemetry, and decoded QUIC ClientHello packet observations. Missing tools or selected skips fail the lane. The separate complete consumer transaction suite includes root-only ECH credential activation, unchanged retry, rotation, process death and compensating rollback. Portable tests do not establish these Linux results or a staging soak.

The complete transport transaction suite runs in four disjoint CI partitions, each with its own fresh systemd runner. All groups are required; collection regressions verify their union equals the complete native transaction suite. The partitions use the measured `recovery-durations.json` profile. This keeps ECH compensation and the earlier upgrade/failure cases within the per-runner budget. Salamander upgrade cases exercise real firewall-owned hops and an unaffected UDP control before/after adoption and compensation.

### AWG dual-stack forwarding and configuration

`make test-awg-dualstack-runtime` selects the complete six-case native lane: single/multiple effective interfaces plus fresh/prior-config systemd activation failure and retained configuration state. It requires an explicitly isolated Linux root/systemd/TUN host and exact pinned AWG sources. Selected skips fail. Canonical nftables, authenticated IPv4/IPv6 TCP/UDP/DNS, constrained MTU, NAT counters, spoofing/cross-instance refusal, revocation and fallback lockdown are exercised directly. The actual Ansible configuration transaction restores complete prior config bytes, MTU, addresses and active/boot state after an injected real systemd activation failure.

Android emulator/native-core evidence is generated by the qualified RIPDPI consumer and verified through `make verify-awg-dualstack-client-evidence`; [the operator procedure](awg-cohorts.md#android-baseline-procedure) names its invocation bindings and the separate physical Android VPN requirements.

## Local AWG source candidate

`build-gate -- make test-awg-source-candidate` builds real baseline and candidate Go/tools pairs using checksum-pinned Go with two jobs. The runner requires a local Docker Unix socket and uses a pinned Ubuntu image with a fixed signed Ubuntu archive snapshot. A checksum-pinned CA package bootstraps snapshot HTTPS without relaxing TLS or repository signatures. Package/source retrieval happens during image construction; runtime acceptance uses `--network=none`. Only explicit public inputs enter the build context, and the uniquely named owned container is removed on success or failure. After uncertain startup, the runner polls its preallocated name for 30 seconds and removes the container once visible; deadline exhaustion explicitly reports unconfirmed cleanup and the owned name rather than treating absence as success. The image remains in the build cache. Public sources use existing GitHub SSH access on port 22 and immutable local Git bundles; every invocation checks the current upstream tags, including peeled annotated tags, before using a warm bundle. The build receives no credentials. Both BuildKit and runtime calls bind the admitted local Docker engine context.

The complete lab exercises both scalar-header shapes across all three mixed/new source pairings, real bidirectional sustained TCP/UDP/DNS and three reconnects, captured H1/H2/H4 header bytes/offsets, two warm owned daemons, complete pair receipt publication, build/readiness failure compensation, sandbox adoption, unchanged PIDs and an unrelated third tunnel. Missing prerequisites fail instead of skipping cases. Portable launcher/contract tests are `tests/unit/test_awg_source_candidate.py`; they do not substitute for that lab.

This is local Linux evidence, including Linux arm64 when run natively on that architecture. It is neither physical Android evidence nor a production pin promotion, production-role readiness transaction or external staging soak.

### Local four-protocol roadmap acceptance

`transport-native-acceptance` runs complete destination isolation, endpoint, AWG binding/dual-stack, ECH/resource, topology and XHTTP delivery suites in an owned Linux root/systemd/TUN environment. On macOS, prepare an owned Linux kernel VM for Hysteria resource cases: the ceiling fixture changes and restores `net.core.rmem_max` and `net.core.wmem_max` from its initial network namespace. Use that owned VM's host network when running container roots; a bridge-network container does not expose these kernel settings. Keep main and consumer roots fresh and run them serially. Run the complete consumer transaction suite in a separate fresh systemd root; its refusal of pre-existing global consumer authority remains mandatory. Run the source-candidate AWG lab with `build-gate -- make test-awg-source-candidate` for real warm pin/unit adoption. All selected cases require `--fail-on-skip`; credentials and authorities are synthetic and isolated. No inventory or operator secret inputs are consumed.

The native runtime CI job has a 60-minute total budget for setup, the complete suite, delivery matrix and cleanup. Per-test deadlines and selected-skip refusal remain mandatory.

`test-xhttp-delivery-matrix` executes every admitted native profile: the three baseline modes and qualified `stream-up` bounded-pool tuning, on primary and distinct-name alternate TLS endpoints. It retains wrong-auth and wrong-SAN failures, independent primary-outage observations, authenticated recovery after rejected publication and ordinary-log privacy. Each endpoint completes two full both-family guarded TCP/UDP/DNS matrices with an idle interval; their observed durations are reported and bounded at 85 seconds. These are local correctness/resource bounds, not a throughput improvement claim.

The owner removed staging soak and external/device client acceptance from the roadmap on 2026-10-16. Local engine processes remain necessary for positive protocol proof. Source completion grants no production promotion authority.

### Complete isolated four-transport acceptance

`make test-four-transport-native` runs the full named completion, lifecycle, firewall hopping and compensation suites in a fresh Linux root with systemd, real TUN and nftables. Set `TRANSPORT_NATIVE_ISOLATED=1` only for an owned throwaway environment. The selected CI job provisions checksum-verified Xray and Hysteria plus both immutable AWG source pairs, then removes its exact labelled container. Core-1 (completion), core-2 (DHCPv6 preflight, lifecycle and hopping) and recovery-1 to recovery-4 run in independent containers; the four recovery groups partition the complete real collection without overlap. Each phase retains a 40-minute bound. The local default runs their entire union. All six CI plans are selected with the native consumer group and required by the aggregate check. The separate `transport-native-acceptance` roadmap target retains its complete local acceptance scope.

The runner refuses workstation execution, pytest selection overrides, dirty tracked source, missing engines, empty results, selected skips and resource cleanup differences. `TRANSPORT_NATIVE_EVIDENCE` names a new private JSON file (default `/var/tmp/transport-native-evidence.json`) containing the exact source SHA, engine digests and case outcomes. Raw diagnostics remain private inside the disposable runner; only redacted JSON is uploaded. This establishes isolated native source/client behavior, with no provider, physical-device or live-fleet acceptance claim.

Use installed SOPS and age binaries on `PATH` for source checks. Crypto fixtures replace `HOME`, so tool shims that read their activation configuration there may refuse before encryption.

### Protocol audit compatibility

The required native runtime job runs `make test-mtg-native-compatibility` with the official checksum-pinned archive, the native FakeTLS parser and rejected publication checks. It makes no Telegram requests. Real P0 recipient and Finalmask traffic runs in `tests/unit/test_p0_client_compatibility_native.py`. Naive native checks cover authenticated CONNECT and failed/reset request-log privacy. These checks use synthetic local identities and do not prove deployed versions, production reachability or physical-client behavior.

## Computed-zero AWG UDP checksum

`test_awg_source_correction.py` checks exact source and asset admission without claiming native traffic. `test_awg_corrected_native_build.py` checks the native build receipt and alias. Each native AWG builder runs the actual pinned Go completion and segmentation functions with the reviewed test overlay before compilation. The complete native core-1 plan also runs `tests/native/transport_acceptance/test_awg_udp_checksum.py`. It requires the zero-producing IPv6 UDP tuple and an adjacent control to deliver six real DNS replies, with complete pre-NAT checksums and no checksum errors. Keep offloads, authentication and packet guards active in this lane.

## Repository policy checks

The branch-required contexts are `required checks`, `codeql (python)`, `codeql (actions)`, and `PR title`, each bound to GitHub Actions. The first context includes every selected CI job; child contexts are not duplicate branch requirements. PR edits trigger only `pr-title.yml`, so the title is checked again without a restart of the complete CI plan. The same job validates every commit subject in the PR range because `main` is rebase-merged. `test_branch_protection_contract.py` exercises the configuration command through its GitHub API boundary, including migration order, identity refusal, remote failures, readback, and idempotence. The existing aggregate tests retain failure, cancellation, missing-job, and planned-skip coverage.

Dependabot covers Actions, all four provider roots, root and vpnd Python, and the Go helper. Routine updates are grouped weekly after the seven-day cooldown. Galaxy collection updates retain their separate drift check.

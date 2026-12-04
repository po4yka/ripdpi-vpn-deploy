# 0032 — Unit test transport, recovery and delivery decisions

> **Status:** Current · **Type:** decision · **Tier:** —

Status: Accepted — 2026-12-04

## Context

This record covers the pytest suites in `tests/unit/` from `test_spot_check_secrets.py` to `test_vultr_staging_cleanup_guard.py`, and the production code that those tests pin: the secrets spot check, the SSH ownership and sshd recovery bundle, the subscription host mirror and nginx routes, the split-hop profiles, the Tailnet network executor, transport egress and runtime transactions, the REALITY target validator and the ops repository validators. Some of their non-obvious choices were recorded only as source comments. The comment ban removed those comments. This record keeps the decisions that no other document holds. It continues [ADR 0028](0028-unit-test-harness-decisions.md) and [ADR 0029](0029-unit-test-contract-decisions.md). Decisions that already exist in those records, [the tests design notes](../../tests/DESIGN-NOTES.md), [the scripts design notes](../../scripts/DESIGN-NOTES.md), [the Ansible notes](../../ansible/CLAUDE.md), [the subscription host notes](../../ansible/roles/subscription-host/CLAUDE.md), [the Tailnet management notes](../../ansible/roles/tailnet-management/CLAUDE.md), [the firewall notes](../../ansible/roles/firewall/CLAUDE.md), [the split-hop ingress notes](../../ansible/roles/split-hop-ingress/CLAUDE.md), [the public site notes](../../ansible/roles/public-site/CLAUDE.md), [the deploy profiles reference](../reference/deploy-profiles.md), [the testing reference](../reference/testing.md), [the egress proxy how-to](../how-to/egress-proxy.md) or [the CI identities how-to](../how-to/ci-identities.md) are not repeated here.

## Decision

### SSH ownership and sshd recovery

#### Duplicate JSON keys refuse even when the values are equal

The ownership controller refuses a config or contexts document with a repeated key, also when both copies carry the same value. The test repeats an identical entry on purpose. With equal values only the duplicate-key guard can detect the defect, so a test with different values would pass through a later semantic check instead.

Applies to: `scripts/ssh-ownership.py`, `tests/unit/test_ssh_ownership_controller.py`.

#### The previous ownership engine is a frozen, hash-pinned fixture

The bundle tests load the previous ownership-only sshd engine from `tests/fixtures/sshd-ownership-engine-v1.py.txt` and check its SHA-256 before use. The fixture holds the exact bytes of `ansible/roles/baseline/files/sshd_transaction.py` before commit `b23765c9` versioned the ownership receipts. It is not a compatibility runtime. CI and agent checkouts are shallow, so the tests cannot read the engine from Git history. The pinned copy still exercises a real, distinct state parser across engine generations.

Applies to: `tests/unit/test_sshd_bundle.py`, `tests/fixtures/sshd-ownership-engine-v1.py.txt`.

#### Only the test preflight accepts a sticky writable ancestor

The test rewrites the installation preflight of `install-sshd-recovery.yml` so that a group- or world-writable ancestor passes when it has the sticky bit. On a local fixture host the private directory sits below `/tmp`, which is a root-owned sticky ancestor. Production keeps the strict rule: no ancestor with mode bits `022`.

Applies to: `ansible/playbooks/install-sshd-recovery.yml`, `tests/unit/test_sshd_bundle.py`.

#### Activation recovery judges the worker before it starts it

`activation_recovery` refuses a worker whose last execution shows a failed process field, and it does this before it starts the worker unit. The test fixture resets every process field to a fresh successful execution on start. A check after start would therefore see only the fresh result, and the earlier fault would be hidden.

Applies to: `ansible/roles/baseline/files/sshd_migrate.py`, `tests/unit/test_sshd_migrate.py`.

#### The ownership file tuple order is the apply order and the reverse rollback order

The transaction engine publishes the ownership files in the exact tuple order (`sshd_config` first, then the fragments) and rolls them back in reverse order, and the planner requires an unchanged effective policy after each prefix of that tuple. Every prefix must be a valid apply boundary, and every suffix a valid rollback boundary, because a partial apply or rollback stops at one of them. The test writes the files one by one in both directions and checks the effective policy (`permitrootlogin no`) at each boundary, so a reorder cannot open a window.

Applies to: `ansible/roles/baseline/files/sshd_ownership.py`, `ansible/roles/baseline/files/sshd_transaction.py`, `tests/unit/test_sshd_ownership.py`.

#### The ownership configuration fixture lives under the home directory

The sshd ownership configuration fixture is a temporary directory under the user's home directory, not under `/tmp`. The ownership planner refuses a configuration ancestor that is group- or world-writable, with no sticky-bit exception, on macOS and Linux alike. `/tmp` would fail that check before the test reached the behaviour under test.

Applies to: `ansible/roles/baseline/files/sshd_ownership.py`, `tests/unit/test_sshd_ownership.py`.

#### The promotion environment test ignores `__CF_USER_TEXT_ENCODING`

The test that checks the evaluator's environment against the executor allowlist ignores `__CF_USER_TEXT_ENCODING` only; the production executor does not add it. macOS can inject this locale marker into every child process, also into a scrubbed environment.

Applies to: `tests/unit/test_sshd_promotion_proof.py`.

### Subscription host delivery and mirror

#### The mirror fetch normalizes file modes

The fetch script sets the fetched tree to `u=rwX,go=rX`, so payload files become 0644 and directories 0755, whatever modes the restored snapshot carried. Directory permissions then decide who reads the tree. Modes from the build worker must not decide readability for the delivery user.

Applies to: `ansible/roles/subscription-host/templates/vpn-sub-mirror-fetch.sh.j2`, `tests/unit/test_subscription_mirror.py`.

#### Pinned ssh options come before operator ssh options

In the rsync remote shell, `StrictHostKeyChecking=yes` and the pinned `UserKnownHostsFile` come before any operator `ssh_opts`. ssh keeps the first value it reads for an option, so an operator option cannot override host-key pinning. This holds in addition to the `ssh_opts` admission check.

Applies to: `ansible/roles/subscription-host/templates/vpn-sub-mirror-fetch.sh.j2`, `tests/unit/test_subscription_mirror.py`.

#### The rate-limit test uses a closed upstream as its oracle

The native rate-limit test points nginx at a closed upstream port. A 502 then means that the request passed the limiter, and a 404 means that the limiter refused it. Only a status that appears after the limiter can tell a pass from a refusal, because a refusal answers as an unmatched path.

Applies to: `tests/unit/test_subscription_nginx_native.py`.

#### An expired `/sub/` token keeps its payload

An expired `/sub/` token answers 410 with audit outcome `expired`, but the service does not delete the payload. Expiry on `/sub/` is a soft block; expiry on `/bootstrap/` purges the payload and its `.meta` file. The operator can re-enable a long-lived subscription by extending its expiry (the `.meta` sidecar of a legacy pair, or the expiry of its atomic document), without reissuing the device token or payload.

Applies to: `ansible/roles/subscription-host/templates/vpn-bootstrap.py.j2`, `tests/unit/test_vpn_bootstrap.py`.

### Profiles and playbooks

#### Live split-hop profiles carry the served public site origin

The live split-hop Node A profiles set `public_site_canonical_url` to the same served-origin expression as the staging profiles, not to the `all.yml` placeholder. The transport preflight requires the Hysteria masquerade URL to equal the canonical origin, so with the placeholder it refuses the masquerade URL.

Applies to: `ansible/group_vars/vpn-split-hop-ingress-live.yml`, `ansible/group_vars/vpn-split-hop-family-egress-live.yml`, `scripts/transport_semantics.py`, `tests/unit/test_tailnet_management.py`.

#### The rotation play declares no roles

`rotate-credentials.yml` declares no roles. Its `pre_tasks` hold only the `tasks/exact-node.yml` import and read-only asserts, and its first task imports the transport input preflight. Ansible runs roles between `pre_tasks` and `tasks`, so a role would run before input validation. Rotation must bind its exact node and environment and validate its inputs before any other task.

Applies to: `ansible/playbooks/rotate-credentials.yml`, `tests/unit/test_transport_semantics.py`.

#### The UDP audit helper clears the example resource profile

The render helper removes `hysteria.resource_profile` before it applies the case's stated profile. The example secrets document already states a profile, so the unstated case would otherwise inherit it.

Applies to: `tests/unit/test_udp_node_audit.py`.

### Tailnet network executor and promotion

#### The provider lock orders reconcile, timer expiry and the publication marker

`reconcile` reads the receipt without the store lock. This is safe only because the daemon is single-threaded. An expiry timer that saw an expired forward cannot pass the provider lock while the controller persists its successful publication marker; otherwise the timer could roll back a forward whose publication is being recorded. The test waits until the read completes and the timer reaches the provider lock before it changes the receipt. A replacement between the open and the `fstat` leaves a zero-link inode, which `private_fd` refuses.

Applies to: `scripts/tailnet-network-executor.py`, `tests/unit/test_tailnet_network_executor.py`.

#### The controller passes the selected host to the executor

The controller passes the host it already selected to `execute`. A second inventory read could bind the provider and the proof to a different node.

Applies to: `scripts/tailnet-network-controller.py`, `tests/unit/test_tailnet_network_executor.py`.

#### The executor daemon records its identity before it binds its socket

The daemon writes `daemon.json` with its PID identity before it binds its `AF_UNIX` socket. A daemon that fails after spawn must stay identifiable, so a later controller can detect and refuse it. The test forces a bind failure with a 120-character socket path.

Applies to: `scripts/tailnet-network-executor.py`, `tests/unit/test_tailnet_network_executor.py`.

#### The controller refuses a live orphan executor

A controller refuses a live executor daemon that an earlier controller spawned but did not arm before it died. Reuse would borrow the orphan's provider capability without the authorization of the current invocation.

Applies to: `scripts/tailnet-network-controller.py`, `tests/unit/test_tailnet_network_executor.py`.

#### The boot recovery link does not depend on a unit copy change

The firewall role manages the `nftables.service.requires` link to `vpn-tailnet-network-boot-recover.service` with `state: link` on every run, not only when `_firewall_tailnet_recovery_units` changed. A rerun after a partial unit upgrade has no copy change, so the link must repair itself.

Applies to: `ansible/roles/firewall/tasks/main.yml`, `tests/unit/test_tailnet_network_guest.py`.

#### The native promotion test stages its own copy of the tofu binary

The test copies the pinned tofu binary bytes into `tmp_path` with mode 0700 and the test user's ownership. The adapter requires a binary owned by its effective user. CI installs the binary as the runner user, and this isolated lane also exercises root UID and GID transitions.

Applies to: `tests/unit/test_tailnet_network_promotion.py`.

#### Scheduled monitors receive no state credentials

The scheduled monitor jobs (`burn-check`, `asn-drift`, `check-ip-reputation`, `probing-summary`) may read the public address from state, but their cron entries carry only the paths of the encrypted state identity and passphrase files. `terraform-env.sh` admits only a fixed set of `output -raw` reads in that mode and decrypts both files with `sops exec-env` into the environment of that one state read. The Make goals themselves never see the backend credentials or the state passphrase; only the state read needs them.

Applies to: `scripts/install-operator-crons.sh`, `scripts/terraform-env.sh`, `tests/unit/test_tf_state_backup.py`.

### Transport egress, destinations and AWG

#### Interface name matchers keep their name in the kernel digest

The kernel digest maps numeric `oif` and `iif` matchers through the interface index map. `oifname` and `iifname` matchers keep the interface name, and their digest does not change with the index. Name matchers are a different wire authority from index matchers; mapping them through indexes would mix the two.

Applies to: `scripts/transport_egress_kernel.py`, `tests/unit/test_transport_egress_kernel.py`.

#### Only WARP skips recursive unit verification errors

The published-unit verification passes `--recursive-errors=no` only when `transport_egress_warp_enabled` is true. All other egress verifies fully recursively. At that point only WARP still depends on a masked vendor unit, which fails recursive verification.

Applies to: `ansible/roles/transport-egress/tasks/stage.yml`, `tests/unit/test_transport_egress_role.py`.

#### The gateway restarts before the normalizer in the bind proof

The test stops and starts the gateway unit before it restarts the normalizer. Native mappings then reset before the normalizer creates its fresh in-memory UDP pools. The normalizer gets exactly one immediate restart, with no retry around bind failures. Stale gateway mappings would otherwise hide whether the immediate bind succeeds while TIME-WAIT tuples remain.

Applies to: `tests/unit/test_transport_normalizer_native.py`.

#### Native firewall probes use a distinct tuple per case

Each UDP probe uses a tuple of destination, port and source port that no earlier probe used; a fixed source port such as the Tailnet default 41641 recurs only with a different destination port. An earlier accepted datagram would create an established conntrack entry, which exempts a later negative case from the policy under test and gives a false pass.

Applies to: `tests/unit/test_transport_audit_network_native.py`.

#### Only macOS maps the dedicated gateway address to `127.0.0.1`

On darwin the autouse fixture rewrites binds and connects to `127.0.0.55` onto `127.0.0.1`. Linux CI uses the real dedicated gateway address. macOS has one loopback alias by default. These fixture peers test the wire contract; Linux CI tests native address isolation.

Applies to: `tests/unit/test_transport_destination_boundary.py`.

#### An occupied UDP twin port counts as the intended collision

When the test binds its occupying UDP socket and gets `EADDRINUSE`, it closes the socket and continues. It raises any other error. A UDP socket that already holds that port produces the collision the test needs.

Applies to: `tests/unit/test_transport_destination_boundary.py`.

#### The failover client timeout exceeds the server connect deadline

The test client timeout is `limits.connect_seconds + 1`. The test must observe the server's connect deadline, not a client read timeout that fires at the same moment.

Applies to: `tests/unit/test_transport_destination_failover.py`.

#### The WARP TUN test runs in private namespaces

The fixture runs under `unshare --net --mount --propagation private` with a tmpfs over `/run/netns`. The test can then use the canonical adapter and namespace names without collision with host state.

Applies to: `tests/unit/test_transport_warp_tun_native.py`.

#### A trailing byte makes a new AWG binary generation

The warm test creates a new `amneziawg-go` generation by appending a NUL byte to the executable. ELF accepts trailing data, so the binary still runs, but its content address changes. This proves a content-addressed generation, not an inode-only copy.

Applies to: `tests/unit/test_topology_awg_warm_native.py`.

#### AWG redraw offsets follow the generator draw order

The injected `randbelow` offsets follow the draw order `jmin`, `jc`, `jmax - jmin`, `s1`, `s2`, then `listen_port`. The first draws give equal sizes (207 bytes), the next give the published set, and the last give accepted minima. A change to the draw order silently changes which rejection path the test exercises, so change the offsets together with the order.

Applies to: `scripts/transport_semantics.py`, `tests/unit/test_transport_semantics.py`.

#### The AWG IPC socket can live under `/run/wireguard`

Readiness accepts the IPC socket at `/run/amneziawg/<interface>.sock` or `/run/wireguard/<interface>.sock`. The upstream userspace implementation can use the WireGuard-compatible IPC directory on this platform.

Applies to: `tests/unit/test_transport_semantics_native.py`.

### Runtime transactions and native admission

#### Probe-matrix nginx files pass by reference

A `no_log` `set_fact` stages the probe-matrix `nginx_transaction_files` list as `_probe_matrix_nginx_files`, and the include passes it as a reference expression. The list holds the TLS private key. An inline list in the include vars would show it in Ansible output.

Applies to: `ansible/roles/probe-matrix-target/tasks/enable.yml`, `tests/unit/test_transport_p2_lifecycle.py`.

#### Runtime acceptance fixtures use resolved paths

The fixture calls `tmp_path.resolve()` before it builds the live and state directories. On macOS a temporary path under `/var` is a symlink alias of `/private/var`, and the publisher refuses paths that are not canonical.

Applies to: `tests/unit/test_transport_runtime_acceptance.py`.

#### An unclaimed staged scratch directory stays

After an interruption at `staged-0` the orphan scratch directory keeps its inode and is not removed. No persisted inode claim exists for it, so it cannot block a retry, and without a claim the transaction has no authority for speculative cleanup.

Applies to: `ansible/roles/runtime-release/files/transport_runtime_transaction.py`, `tests/unit/test_transport_runtime_acceptance.py`.

#### Native refusals must come from native admission

Negative native cases keep every earlier gate satisfied, so the refusal comes from the native runtime:

- The first-install refusal supplies a freshly generated valid RSA key that does not match the certificate. A valid key passes checksum-verified acquisition and PEM preflight, so native TLS admission must refuse it.
- A parser-refusal candidate stays a parseable JSON or YAML document and changes only a semantic field: the Xray inbound stream network or the Hysteria listen address. A decode error in Python would not prove native admission.

Applies to: `tests/unit/test_transport_runtime_acceptance_native.py`.

#### Crash recovery tests kill a real publisher process

Each interruption, from `staged-0` to `committed`, is a `SIGKILL` of a separate publisher process at its checkpoint, never an exception raised in a fixture. Recovery must re-adopt the real frontend and prove native traffic. An exception unwinds through `finally` and cleanup paths that a real crash skips, so it does not exercise durable-state recovery.

Applies to: `ansible/roles/runtime-release/files/transport_runtime_accept.py`, `tests/unit/test_transport_runtime_acceptance_native.py`.

#### A forked test worker always ends with `os._exit`

The forked commit worker ends in a `finally` block that calls `os._exit`: status 2 after it prints the traceback of an exception, 1 when the commit returns without the expected kill. The parent requires death by `SIGKILL`, so either status fails the case. A forked child that unwinds normally would return into the copy of the parent's pytest session and go on running tests in the child process.

Applies to: `tests/unit/test_transport_runtime_acceptance_native.py`.

#### Runtime tree snapshots compare inode and metadata

The snapshot records inode, mode, UID, GID, link count and content for every node. The accepted receipt claims nodes by inode, so a replacement file with identical bytes is still a change that the test must detect.

Applies to: `tests/unit/test_transport_runtime_adapter.py`.

#### The unresolved-firewall test removes the rollback firewall precondition

The test removes the first task of the fixture's transport-egress `rollback.yml`. That task requires the restored firewall first, an order that cannot hold when firewall compensation stays unresolved.

Applies to: `tests/unit/test_transport_site_transaction.py`.

#### Every operator site file is declared in the ingress request

Every file of an operator-owned site tree, for the public site and the REALITY self-steal site, also pages outside the bundled layout, is declared one by one in the ingress transaction request. The begin task reads the operator tree before it declares owner paths. The site journal refuses a publication path that it did not declare. An undeclared operator page outside the bundled layout caused such a refusal before.

Applies to: `ansible/playbooks/tasks/transport-ingress-begin.yml`, `ansible/roles/reality-self-steal/tasks/operator-site.yml`, `tests/unit/test_transport_site_transaction.py`.

#### The reporting fixture removes the snapshot `item` variable

The fixture removes `item` from `merge_render_vars()` before it runs real Ansible tasks. Standalone snapshot rendering injects `item`, but real Ansible loops own that variable, and the injected value would shadow it.

Applies to: `tests/unit/test_transport_validation_reporting.py`.

### Secret handling in validators and fixtures

#### Invalid YAML diagnostics carry no file content

The secrets spot check reports invalid YAML without any content from the file. The file can hold secret material.

Applies to: `scripts/spot-check-secrets.py`, `tests/unit/test_spot_check_secrets.py`.

#### Synthetic secret fixtures are assembled at run time

The synthetic PEM private-key header and the synthetic Tailscale token are built by string concatenation, not written as one literal. A literal would make repository secret scanning (gitleaks) report the fixture. [ADR 0029](0029-unit-test-contract-decisions.md) applies the same rule to placeholder tokens.

Applies to: `tests/unit/test_validate_ops_repo.py`, `tests/unit/test_validate_ops_request.py`.

#### The tamper fixture offsets the plan inode

The tampered `plan_binding` identity adds 1 to the recorded plan inode (`identity[1]`), not to the evidence file inode. The evidence inode plus 1 can equal the real plan inode, which would make the tampered binding valid by accident and the test flaky.

Applies to: `tests/unit/test_vultr_staging_cleanup_guard.py`.

### REALITY target validation

#### The fixture finds its ingress address with a UDP connect

The fixture connects a UDP socket to `192.0.2.1` port 9 and uses its `getsockname()` address as the ingress address, unless `REALITY_TEST_PUBLIC_IP` overrides it. A UDP connect only selects a route and a source address; it sends no packet.

Applies to: `tests/unit/test_validate_reality_target.py`.

#### The h2 reply is hand-encoded

The fixture's h2 reply is an empty SETTINGS frame followed by a HEADERS frame on stream 1 with the HPACK indexed field `:status 200` and the END_HEADERS and END_STREAM flags. Change the bytes only together with that frame layout.

Applies to: `tests/unit/test_validate_reality_target.py`.

#### The timeout test never signals the recorded child

The budget timeout test accepts a missing process or a zombie, and polls up to 30 times at 50 ms. A killed descendant can stay a zombie until its platform reaper runs. If the child survives, the test fails without a signal, because the recorded PID may already belong to an unrelated process.

Applies to: `tests/unit/test_validate_reality_target.py`.

#### The large-certificate case exceeds 64 KiB

The large-certificate fixture is larger than 64 KiB. That exceeds ordinary pipe buffers, so the test proves that TLS evidence collection does not depend on a shell reader that drains a pipe.

Applies to: `scripts/reality_target_validation.py`, `tests/unit/test_validate_reality_target.py`.

## Consequences

A change to this code or these tests must keep each property above. The production properties are the duplicate-key refusal, the strict preflight ancestor rule, activation recovery before worker start, the ownership file order, the mirror mode normalization and ssh option order, soft `/sub/` expiry, the served origin in live split-hop profiles, the role-free rotation play, the executor lock order, host pass-through, daemon identity and orphan refusal, the unconditional boot recovery link, credential-free monitors, name-based interface digests, WARP-only recursive error skipping, the `no_log` probe-matrix file list, retained unclaimed scratch, file-by-file site declarations and content-free YAML diagnostics. A test that pins one of them is often its only guard.

If a change ignores these decisions, a test passes for the wrong reason or production regresses quietly. A late recovery check hides a failed worker. A reordered ownership tuple opens a window with root login. An operator ssh option disables host-key pinning. A placeholder origin stops the live Hysteria preflight. A role in the rotation play mutates the host before input validation. An orphan executor lends its provider capability to a new invocation. A stale boot recovery link survives a partial upgrade. A monitor job gets the state passphrase. A key in include vars appears in Ansible output. Probes that share a conntrack tuple, exceptions instead of kills, or byte-only snapshots let a native test pass without proof, and a forked worker that unwinds runs the rest of the suite a second time in the child.

## Alternatives considered

- Reading the previous ownership engine from Git history: rejected, because CI and agent checkouts are shallow.
- Checking the worker state after activation recovery starts it: rejected, because the start resets the process fields that show the fault.
- Raising an exception in a fixture to simulate a crash: rejected, because unwinding runs cleanup paths that a real crash skips.
- Comparing only file bytes in runtime tree snapshots: rejected, because the receipt claims nodes by inode.
- Malformed JSON or YAML as a parser-refusal candidate: rejected, because Python decoding, not native admission, would refuse it.
- A second inventory read in the executor: rejected, because it can bind the proof to another node.
- Inlining the probe-matrix file list in include vars: rejected, because it holds the TLS private key.

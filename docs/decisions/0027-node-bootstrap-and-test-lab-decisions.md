# 0027 — Node bootstrap seed and test lab decisions

> **Status:** Current · **Type:** decision · **Tier:** —

Status: Accepted — 2026-12-04

## Context

This record covers two areas. The first is the shared Terraform node bootstrap in `terraform/shared/`: the cloud-init template and the SSH host key seed installer. The second is the test harness: the shared pytest fixtures in `tests/conftest.py` and `tests/address_attestation.py`, the bats suites in `tests/bats/`, the owned Linux labs in `tests/integration/`, and the native lanes in `tests/native/`. Some of their non-obvious choices were recorded only as source comments. The comment ban removed those comments. This record keeps the decisions that no other document holds. Decisions that already exist in [the tests design notes](../../tests/DESIGN-NOTES.md), [the tests folder notes](../../tests/CLAUDE.md) or [the firewall role notes](../../ansible/roles/firewall/CLAUDE.md) are not repeated here.

## Decision

### Node bootstrap

#### The verified seed key replaces an invalid image host key

When the image already has an Ed25519 host key, the installer compares it with the verified seed key. A `ValueError` or `SubprocessError` during that comparison does not stop the bootstrap. The installer continues and replaces the image key with the verified seed key. An image can ship a key that fails validation. The verified seed key is the authority, so a mismatched or unreadable key is overwritten. Boundary failures (symlink, non-regular file, extra hard links) still refuse.

Applies to: `terraform/shared/bootstrap-ssh-seed.py`.

#### The cloud-init users list has no `default` entry

The `users` list holds only the managed admin user. A `default` entry would keep the image's stock account, with its passwordless sudo and any SSH key that the provider injects, next to the one admin user that this stack manages.

Applies to: `terraform/shared/cloud-init.yaml.tftpl`.

### Shared fixtures and harness

#### The attestation fixture derives `bulk` from `tls`

When a test does not set `bulk`, the fixture sets it to `pass` when `tls` passes and to `not_run` otherwise. The bulk probe runs only after a completed TLS handshake, so any other combination is an impossible record.

Applies to: `tests/address_attestation.py` (`attestation`).

#### Fixture vantage records use documentation ASN 64496

`TEST_ASN` is an RFC 5398 documentation ASN. No hoster tier lists it, so address admission warns and admits the fixture address instead of refusing it.

Applies to: `tests/address_attestation.py` (`TEST_ASN`).

#### The vantage fixture tolerates a missing attestation module

If `address_attestation` cannot be imported, `admitted_fixture_vantage` returns an empty environment. Harness tests copy `conftest.py` into a tree without the admission gate, and nothing in that tree materializes a bundle.

Applies to: `tests/conftest.py` (`admitted_fixture_vantage`).

#### The pinned engine PATH holds only stubs

`pinned_engines` returns a `PATH` that contains only the stub directory. A real sing-box or Xray elsewhere on the host must not satisfy a version pin check.

Applies to: `tests/conftest.py` (`pinned_engines`).

#### The shard report depends on hook order

- The `pytest_collection_modifyitems` wrapper runs first and records the expected node IDs before it yields, so before marker and `-k` filtering and before pytest-split selection. It records the selected set after the yield. The report must compare the full collection with the selected shard to prove that the groups are disjoint and complete.
- An xdist worker sets `workeroutput["shard_collection"]` before it yields to the inner `pytest_sessionfinish` hooks. xdist sends `workeroutput` when those inner hooks return, so a later assignment is lost.
- The controller yields to the inner `pytest_sessionfinish` hooks before it builds the report. It must see the final skip verdict and the duration file that pytest-split has just written.

Applies to: `tests/conftest.py` (shard report plugin).

#### bats suites test real transactions and leave runtime order to unit tests

- `bootstrap-secrets` must leave every device credential list (`xray`, `hysteria` and `naive_secrets` clients) empty. The first device enrollment owns all per-device credentials: one UUID, shortId and peer key per device. The SOPS stub exposes only synthetic output.
- The new-client atomicity suite runs real all-profile `new-client` transactions with real `sops` and injects only the selected encryption failure. Atomicity must be proven on the real transaction path, not on stubbed steps.
- The restore dry-run case checks only that the printed plan lists `make decrypt` before the first tagged deploy. `tests/unit/test_deploy_controller.py::test_restore_runtime_secrets_reach_the_first_tagged_deploy` covers the real Make, decrypt and controller sequence, so the bats case does not repeat it.

Applies to: `tests/bats/bootstrap_secrets_validation.bats`, `tests/bats/new_client_atomic.bats`, `tests/bats/restore_dryrun.bats`.

### Lab diagnostics

#### Lab failures expose only categorical diagnostics

- A failed local AWG lab command raises an `AssertionError` that names only the executable (`argv[0]`), never the full arguments or output. The commands carry AWG configurations and keys, which must not reach assertion text or CI logs.
- A mismatched native MTG command outcome raises `native-command-outcome-mismatch` with only the `failure_context` summary: the return code, a fixed task label and fixed categories, never raw output. Ansible and mtg can put (synthetic) credentials in error text. The harness keeps the same categorical diagnostic contract as the production validator.

Applies to: `tests/integration/awg_source_candidate/acceptance.py` (`command`), `tests/native/mtg_compatibility.py` (`command`, `failure_context`).

#### The MTG harness labels a failure with the first failed task

`failure_context` labels a failed Ansible run with the first failed task. It uses the last task only when no task failed explicitly. An always-run cleanup task runs last, so a label from the last task hides the cause behind the cleanup.

Applies to: `tests/native/mtg_compatibility.py` (`failure_context`).

### AWG labs

#### The echo service proves bidirectional delivery

Both directions carry generated application data. DNS is checked with a real UDP query and response. An open port is not evidence that the resolver accepts traffic.

Applies to: `tests/integration/awg_source_candidate/acceptance.py` (`ECHO`, `PROBE`).

#### The probe starts from the reconnected initiator

`probe` sends first from the peer that has just reconnected, then from the retained peer. The reconnected peer starts the new handshake. The retained peer can keep the previous transport session until it receives that handshake.

Applies to: `tests/integration/awg_source_candidate/acceptance.py` (`probe`).

#### The wire capture restarts both peers

The lab restarts both AWG peers after the capture starts. The capture must contain a fresh authenticated handshake so that the header and signature packet checks have data.

Applies to: `tests/integration/awg_source_candidate/acceptance.py` (wire capture).

#### Native AWG labs use reserved ranges as public stand-ins

Native AWG labs model the public internet on uplink `up0` with ULA addresses in `fd88::/64` and IPv4 benchmarking addresses in `198.18.0.0/15`. The lab deny lists remove `fc00::/7` and `198.18.0.0/15` from the production destination deny sets. Production denies both ranges, so without this change the stand-in destinations are unreachable and the traffic tests cannot pass.

Applies to: `tests/unit/test_awg_dualstack_native.py` (`LAB_AWG_DESTINATION_DENY_V4`, `LAB_AWG_DESTINATION_DENY_V6`), `tests/native/transport_acceptance/test_awg_udp_checksum.py`.

### Owned transport labs

#### Lab services are real unit files

The destination lab writes its services as unit files under `/etc/systemd/system`. A real unit file expands `%d` exactly like the deployed unit. A transient `systemd-run` unit escapes argument specifiers.

Applies to: `tests/integration/transport_destination_boundary/fixture.py` (`unit`).

#### Engine binaries are copied into the owned library

The lab copies the verified Xray and Hysteria binaries byte-exact into its owned library directory and verifies them again. The fixture cache can have root-private parent directories that the service users cannot traverse.

Applies to: `tests/integration/transport_destination_boundary/fixture.py` (`start`).

#### Labs enable the Xray access log

The labs set `xray_access_log_enabled=True`. Peer attribution and rotation evidence come from the access log. Production renders the access log as `none` unless the policy rate limiter consumes it.

Applies to: `tests/integration/transport_destination_boundary/fixture.py`, `tests/integration/transport_runtime_acceptance/fixture.py`.

#### The runtime lab removes renderer runtime-path defaults

The runtime lab removes the derived transport and Xray runtime variables (`_transport_egress_*`, `transport_egress_runtime_binary`, `xray_runtime_binary`, the Xray asset directories and related values) from the merged render context. Renderer defaults describe a static pin. Convergence must resolve the current runtime fact on every upgrade and must not keep that asset path.

Applies to: `tests/integration/transport_runtime_acceptance/fixture.py` (`__init__`).

#### The runtime lab claims only absent authority

- The lab refuses to start when any listed transport path, unit, kernel table or storage path already exists. It must never retire live transport authority.
- An existing `/usr/local/bin/xray` is accepted only when it matches the pinned artifact hash. The lab moves it aside by rename, which keeps its inode, and renames it back at cleanup. CI owns that exact artifact. An unknown installer binary is never adopted or replaced.
- Cleanup removes the listed transport directories only after a successful claim. They were absent before the claim. After a failed claim of existing authority, nothing is removed.

Applies to: `tests/integration/transport_runtime_acceptance/fixture.py` (`setup`, `__exit__`).

#### The Xray upgrade case runs as staging

The runtime lab's Xray upgrade case sets `env` to `staging` before it moves the pin to v26.5.3. That version is not in `xray_runtime_production_versions`, and the xray-runtime role refuses an unlisted pin unless `env` (or `ENV`) names a staging, canary or CI environment. Without the override the case would test the production refusal instead of the upgrade.

Applies to: `tests/integration/transport_runtime_acceptance/fixture.py` (`upgrade`).

#### `/run` is bind-mounted only when it is not a mountpoint

The lab bind-mounts `/run` onto itself only when it is not already a mountpoint, then makes it `rshared`. In the owned systemd container `/run` is already a tmpfs. A new bind mount over the live propagation directory of systemd between protocol cases breaks it.

Applies to: `tests/integration/transport_runtime_acceptance/fixture.py` (`setup`).

#### Interruption targets the invocation's own publisher

Before it interrupts the publisher, the lab finds the publisher process and walks its parent chain to confirm that it belongs to this invocation. The scope also owns module workers in separate sessions, so session membership alone does not identify the publisher.

Applies to: `tests/integration/transport_runtime_acceptance/fixture.py`.

#### The lab retires the retained deny guard by receipt

Cleanup calls `retire_owned_guard` for the final deny guard. First-install compensation keeps the deny guard also when no helper or configuration state existed before. The private receipt, not the restored files, proves that the lab owns the guard.

Applies to: `tests/integration/transport_runtime_acceptance/fixture.py` (`retire_owned_guard`).

#### Probe startup holds the UDP port until exec

The launcher holds the reserved UDP socket for 8 seconds and closes it just before it executes the Hysteria server. A cold TLS startup can satisfy a process or port check before it can complete a handshake. The case must exercise that window.

Applies to: `tests/integration/transport_runtime_acceptance/hysteria_probe_startup.py`.

#### An abnormal worker exit fails the parent scope

When a worker does not return normally, the fixture records a failure and sets `stop`. This also applies to control exceptions that `except Exception` does not catch. A successful parent scope must not hide an abnormal worker exit.

Applies to: `tests/integration/transport_warp_tun/fixture.py` (`worker`).

#### The gateway drops privileges after it enters the namespace

`ip netns exec` runs as root. The launcher then clears supplementary groups, sets the gid and uid, and executes the real Xray binary. Entering a namespace needs privilege. The gateway itself must run under its service identity.

Applies to: `tests/integration/transport_warp_tun/fixture.py` (`start_gateway`).

### Port-hopping labs

#### Hop counters live in a lab-owned table ahead of the redirect

The labs install per-port counters in a lab-owned `inet` table. The runtime lab also installs the exact rendered `hysteria-port-hopping` redirect there, after the counters. The native hopping suite hooks its counter chain at priority `raw`, before the role-owned NAT chain. A lab must not adopt or change the host firewall. After NAT the destination port is rewritten, so counters after NAT lose the per-port counts.

Applies to: `tests/integration/transport_runtime_acceptance/fixture.py` (`enable_hysteria_hopping`), `tests/native/transport_acceptance/test_hopping.py`.

#### The hopping client runs in a separate namespace

The native hopping client starts in its own network namespace, connected by a veth. Port-hopping NAT is in PREROUTING. Locally generated traffic goes through OUTPUT and does not reach the rule under test.

Applies to: `tests/native/transport_acceptance/test_hopping.py`.

#### Hopping teardown stops units before it deletes namespaces

`stack.close()` stops the systemd units before the test deletes its forward and client namespaces. A unit that is bound to a namespace must stop first. Deleting the namespace under a running unit leaves the unit in an undefined state.

Applies to: `tests/native/transport_acceptance/test_hopping.py`.

### MTG legacy adoption

#### The legacy fixture reproduces the raw archive publication

The legacy fixture publishes the official mtg archive with `runtime_release_artifact_type: binary` through the real shared runtime-release installer, which writes its immutable receipt. This reproduces the defect of the old role exactly: a tarball published as an executable. Changing the artifact type to the correct value removes the scenario under test.

The fixture then runs runtime-release again with the same upstream version and the corrected `archive` artifact type. That run must not replace the legacy publication, the existing receipt stays authoritative, and the validator must refuse native execution of the published bytes. Receipts are immutable per identity, so the same upstream identity cannot repair the published bytes. A correction needs a new identity.

Applies to: `tests/native/mtg_compatibility.py`.

## Consequences

- A change to the seed installer keeps the verified seed key authoritative over an image key and keeps refusal for boundary failures. A change to the cloud-init template does not add `default` to `users`.
- A change to the shard report plugin keeps the hook order. Otherwise the report compares the wrong sets, or xdist workers send an empty collection and the aggregate lane fails.
- Lab assertions and harness errors carry executable names and fixed categories only. Raw output in an assertion can publish key material to CI logs.
- Owned labs claim only absent resources and clean up only what they claimed. A lab that adopts existing authority can retire a live transport or the CI Xray binary.
- Hopping evidence comes from counters before NAT and from traffic that enters through PREROUTING. If either is moved, the suite passes without proof that the redirect works.
- The Xray upgrade case keeps `env` at `staging` while its target pin is outside the reviewed production list.
- The MTG legacy fixture keeps the wrong artifact type on purpose. A fix to the fixture removes the regression it protects.

## Alternatives considered

- A `default` cloud-init entry: rejected, because it keeps the stock image account with passwordless sudo and provider-injected keys.
- Transient `systemd-run` units for lab services: rejected, because they escape argument specifiers and do not expand `%d` like the deployed unit.
- Counting hop ports after NAT, or sending hop traffic from the server namespace: rejected, because the destination port is rewritten after NAT and local traffic bypasses PREROUTING.
- A new bind mount over `/run` in every case: rejected, because it breaks the live systemd propagation directory in the owned container.

The comments recorded no other alternatives.

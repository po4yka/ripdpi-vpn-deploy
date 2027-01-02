# Backlog

> **Status:** Current · **Type:** reference · **Tier:** —

Planned work for this repository. There are no statuses: an item stays here until the pull request that finishes it deletes it, and Git history keeps the record. Order inside a section is by priority; high means that the item affects access, recovery or security of the live fleet now. Each item states why it exists and when it is done. The `history` line points to the commit that still holds the item's earlier task record and OpenSpec material; read it with `git show <sha>:<path>`.

Behaviour lives in [the living specs](specs/README.md); a pull request that changes behaviour updates the matching spec in the same commit. Reasons for non-obvious trade-offs live in [the decision records](decisions/README.md).

## Now

Work that was started. Finish or move it before new work.

### Close UDP transport, firewall and split-hop gaps from the fleet audit

A UDP transport node answers on TCP where it answers on UDP, does not send at a fixed rate, has an explicit connection tracking budget and carries TCP through the AmneziaWG tunnel on a constrained path; split-hop egress works on any provider uplink name and cannot reach private destinations. Source: the 2026-11-20 repository and live fleet audit.

Done when:

- With `hysteria_masquerade_tcp`, the Hysteria configuration and the listener manifest carry the TCP masquerade listeners, without TCP/80 when native ACME is configured; `vpn-p2-udp` enables it and selects a BBR congestion default.
- The baseline sysctl policy sets the connection tracking budget and UDP timeouts and `fs.file-max` 2097152.
- The firewall clamps forwarded AmneziaWG TCP to the instance MTU, accepts scoped DHCPv4 replies and drops split-hop egress traffic to private destinations; the AmneziaWG MTU default is 1280.
- Split-hop egress follows the observed uplink and the ingress listen port, and its policy loader is sandboxed and stays active.
- Production admission refuses the published junk triple or padding pair; the cohort fingerprint handles an absent `wire_profile` and refuses other gaps without changing valid output.
- A node-local masquerade origin, a per-source connection limit, a listener family split, the generation controller capability set and the split-hop ingress `PostDown` stay out of scope with recorded reasons.

<sub>was `ANS-1795163654691828` · bug · priority high · risk high · history: `openspec/changes/ans-1795163654691828-udp-node-audit-hardening/` at `1b55dc26b65c`</sub>

### Deliver resumable fleet maintenance and verified operator recovery

Deliver resumable existing-node maintenance, complete release input validation and verified private operator recovery. Then connect serial rollout, restore checks, passive drift checks, bounded address maintenance, real engine CI and routine credential separation to those commands.

Done when:

- All ten requirements in the linked change have observed behavior tests.
- Required local and exact-revision hosted checks pass, with environment limits recorded separately from actual source failures.
- Source changes are reviewed and merged; required existing-host changes pass canonical preview, rollout and scoped live acceptance.
- Private configurations and recovery reflect the accepted runtime, and the offsite encrypted operator kit passes independent download and manifest checks.

<sub>was `OPS-1793686022000048` · feature · priority high · risk high · history: `openspec/changes/resumable-fleet-maintenance/` at `1b55dc26b65c`</sub>

### Fix subscription, network and verification failures from the P1 audit

Make subscription delivery recoverable and verify the data path, observations and backup destination before reporting success.

<sub>was `SCR-1797049457431581` · bug · priority high · risk high · history: `openspec/changes/scr-1797049457431581-fix-p1-audit-failures/` at `1b55dc26b65c`</sub>

### Harden the decoy sites against content clustering and bare-address probes

The decoy sites of the nginx-xhttp and reality-self-steal roles cannot be linked through repository-bundled bytes, send no certificate to a handshake that does not name the site, and answer TLS and HTTP probes like an ordinary nginx site. Source: the 2026-11-20 outside probe of the production nodes.

Done when:

- Both roles refuse an operator-owned tree with a file byte-identical to a bundled file, under every environment label, and publish no dot path other than `.well-known`.
- Each nginx-xhttp TLS port has a default server that refuses a handshake without SNI or with a foreign name and answers a foreign Host with the site 404.
- Every TLS server of both roles accepts TLS 1.2 and TLS 1.3 with the groups X25519, prime256v1 and secp384r1.
- The self-steal role raises the nginx connection limits, requires 30 days of certificate lifetime and offers an opt-in TCP/80 redirect that follows the listener contract.
- The XHTTP locations keep idle streams for one hour and answer the listed upstream statuses with the site 404.

<sub>was `ANS-1795163402704344` · bug · priority high · risk high · history: `openspec/changes/ans-1795163402704344-decoy-site-probe-hardening/` at `1b55dc26b65c`</sub>

### Implement executable Path A recovery with crash resume

Execute the supported UpCloud Path A recovery from reviewed Git and SOPS, resume by observed postconditions after failure, and retain device continuity through a surviving dedicated publisher.

Done when:

- Exact manifest, source, account, resource and saved-plan admission precedes mutation.
- Real provisioning, management admission, full deployment and final device acceptance execute.
- Lost responses and process interruption resume without duplicate creation or invented proof.
- Dedicated publisher topology and UpCloud support are explicit; destroyed publisher recovery remains excluded.
- Positive workflow and failure regressions, local gate, independent review, PR and main CI pass.
- No live deployment is performed or claimed during source delivery.

<sub>was `OPS-1792678016174902` · feature · priority high · risk high · history: `openspec/changes/executable-recovery/` at `1b55dc26b65c`</sub>

### Migrate devices safely during server replacement

Move affected devices to a replacement server through reviewed credential preparation, stable subscription publication, resumable progress and explicit client-path acceptance before old-node retirement.

Done when:

- Discover the exact affected active delivery set and preserve per-device identities, unrelated target users and source access during overlap.
- Publish usable replacement profiles to existing token URLs with unchanged expiry, revocation enforcement, exact-byte reconciliation and rollback.
- Distinguish published, received and tested states; paired client exports are explicit and work for all four baseline transports without a mandatory backend.
- Gate blue-green completion on every participant; interrupted/concurrent/stale operations fail safely and can resume known completed boundaries.
- Real local publication and encrypted transaction regressions, client tests, required local gates, independent review and protected PR/main CI pass.
- Refusal-only paths, mocks or controller receipts do not prove live server or physical-device acceptance; no such operation is included in this source task.

<sub>was `OPS-1792673523985723` · feature · priority high · risk high · related: `po4yka/RIPDPI#TRN-1792673614153980` · history: `openspec/changes/device-server-migration/` at `1b55dc26b65c`</sub>

### Rebuild cloud VPN service with automatic HTTPS renewal

Describe the observable outcome.

<sub>was `OPS-1792927264049641` · feature · priority high · risk high · history: `openspec/changes/ops-1792927264049641-rebuild-cloud-vpn-service-with-automatic-https-renewal/` at `1b55dc26b65c`</sub>

### Repair privilege and input boundaries from the deployment audit

Repair the privilege, privacy and input boundaries identified in the deployment audit.

Done when:

- Isolate Realm TLS, protect bearer logs and use anonymous AWG endpoint tags.
- Validate credentials, permissions, service inputs and provider identities.
- Preserve share delivery and report intake, retire owned mirror helpers and exercise the declared operator and CI behavior.

<sub>was `SEC-1795869545417758` · bug · priority high · risk high · history: `openspec/changes/repair-audit-privilege-boundaries/` at `1b55dc26b65c`</sub>

### Repair protocol identity and delivery audit boundaries

Repair the eight confirmed protocol audit boundaries without changing engines, deployment scope, credential authority or existing security gates.

Done when:

- Unmatched subscription requests retain categorical privacy and generated sing-box import/QR targets are served by the existing delivery stack.
- VLESS authentication aliases and AWG cross-instance server/peer conflicts refuse before publication; valid controls remain accepted.
- Parsed Snell/Trojan credentials preserve exact admitted values.
- Unsupported RIPDPI Hysteria hopping refuses; every emitted host retains its extension metadata and the supported sing-box path remains unchanged.
- Certificate preflight rejects incorrect wildcard SANs and accepts valid SANs.
- Regression, full local, security/review and PR CI evidence is recorded; the reviewed source is merged and all required main checks are verified.

<sub>was `SEC-1792301529650686` · bug · priority high · risk high · history: `openspec/changes/protocol-audit-boundaries/` at `1b55dc26b65c`</sub>

### Unify reviewed fleet and device operations

Use one reviewed operation for each deployment, device change and recipient handoff.

<sub>was `OPS-1797062557215404` · feature · priority high · risk high · history: `openspec/changes/ops-1797062557215404-reviewed-control-plane/` at `1b55dc26b65c`</sub>

### Verify operator release inputs and encrypted recovery evidence

Give operators tested release-input checks, encrypted bounded diagnostics and catalog-bound recovery verification, with clear continuation instructions.

Done when:

- Release checks inspect actual archive hashes and members and detect inconsistent APT policy before installation.
- Diagnostics retain encrypted output and the real exit code without plaintext logs or surviving owned processes.
- Kit checks bind selected current catalog references to private files; backup verification downloads, decrypts and verifies the full selected manifest.
- Skills match panel-only operation; continuation reuses scoped authority and reconciles interrupted work.
- Missing task tools fail before history loading; existing task validation remains intact.
- Relevant tests, the required repository gate and independent review have recorded results before the PR handoff. No live service claim follows from local tests.

<sub>was `SCR-1793686598981597` · feature · priority high · risk high · history: `openspec/changes/scr-1793686598981597-operator-workflow-guards/` at `1b55dc26b65c`</sub>

### Accept field analytics end to end on staging with a client

On a staging node and a Pixel or emulator, blocking one protocol with DROP or RST shows: the app classifies the stage, the report is ingested, the alert fires, the bundle marks the endpoint degraded and the client fails over.

Done when:

- A recorded run for one DROP case and one RST case shows all five observations in order with timestamps.
- Evidence follows the vpn-acceptance skill conventions and the verification file has `staging` and `client` set to passed.
- The block is removed and the node returns to its previous state.
- RIPDPI RIPDPI R2 (DGN-1795085357320979), R3 (DGN-1795085498592630) and R4 (DAT-1795085420746769) are done.

<sub>was `TST-1795087041877687` · feature · priority medium · risk high · after: Ingest opt-in client field reports into bounded Prometheus metrics; Generate ripdpi-bundle v3 with endpoint health and field-report config; Detect network blocks from sentinel and client-report divergence · history: `openspec/changes/tst-1795087041877687-field-analytics-e2e-d7/` at `1b55dc26b65c`</sub>

### Add a device-full staging cohort with WARP outbound for refresh acceptance

A disposable staging node can run the WARP outbound backend, so SEC-1795260492741288 can check the WARP namespace refresh under the bounded generation unit. The controller reads the `vpn` map only from tracked cohorts and no cohort enables WARP today.

Done when:

- `vpn-device-full-warp-staging` equals `vpn-device-full-staging` except the WARP toggle and one route; a test pins this.
- The cohort is a guarded family profile and the deploy profile lint passes.
- One disposable node switches to the cohort after first onboarding, connects WARP after a single operator registration, and passes the refresh and reboot check.

<sub>was `ANS-1795357817411977` · feature · priority medium · risk standard · history: `openspec/changes/ans-1795357817411977-device-full-warp-staging-cohort/` at `1b55dc26b65c`</sub>

### Add a disposable staging profile for the p2-udp transports

A disposable staging node dry-runs the `vpn-p2-udp` transport set through the canonical deployment controller with staging secrets only, so `ANS-1795259263103243` can record its p2-udp dry-run. The new cohort `vpn-p2-udp-staging` equals `vpn-p2-udp` with monitoring, watchdog and backup off and uses the generated staging origin.

Done when:

- `ansible/group_vars/vpn-p2-udp-staging.yml` equals the `vpn-p2-udp` map except the three roles, and a test pins that.
- The profile is a family profile and `scripts/check-deploy-profile.py` passes.
- Its listener manifest equals the `vpn-p2-udp` manifest.
- Its origin renders to the origin that `scripts/ci-bootstrap-secrets.sh` writes.
- `docs/reference/deploy-profiles.md` names the profile and its dry-run inputs.

<sub>was `ANS-1795351855549662` · feature · priority medium · risk standard · history: `openspec/changes/ans-1795351855549662-p2-udp-staging-profile/` at `1b55dc26b65c`</sub>

### Add an address family to the public listener contract

Each public listener states its address family once, in the Terraform `public_listeners` contract, and the provider firewall, the node nftables ruleset and the live verifier open only that family. Follow-up of the fleet audit change `ANS-1795163654691828`, which declined a node-only family restriction because it would disagree with the provider firewall and the verifier.

Done when:

- `public_listeners` entries accept `family` (`ipv4`, `ipv6`, `dual`); an absent field means `dual` and changes nothing.
- Every provider root opens only the stated family, with mock-provider tests.
- The listener contract check refuses a manifest family that differs from the contract.
- The node ruleset and the live verifier follow the stated family.
- A disposable staging node refuses the closed family at the provider and on the node.

<sub>was `TFR-1795259722029222` · feature · priority medium · risk high · history: `openspec/changes/tfr-1795259722029222-listener-contract-address-family/` at `1b55dc26b65c`</sub>

### Add split-hop staging cohort profiles for Node A and Node B

The canonical deployment controller can stage both split-hop nodes for `ANS-1794231660855533`: Node B through a listener-free egress cohort, Node A through ingress and family-egress cohorts that keep every `device-full-staging` transport.

Done when:

- `vpn-split-hop-egress-staging`, `vpn-split-hop-ingress-staging` and `vpn-split-hop-family-egress-staging` exist outside `family_profiles` with same-file research allowlists, and `scripts/check-deploy-profile.py` passes.
- The no-listener promotion test admits the shipped Node B profile; a contract test pins both Node A profiles to `device-full-staging` plus their split-hop toggles.
- The split-hop pilot guide no longer directs operators to host vars and states the fresh Node A cohort sequence.
- A staging dry-run of each node with its cohort is recorded under `ANS-1794231660855533`.

<sub>was `ANS-1794322927427537` · feature · priority medium · risk standard · history: `openspec/changes/ans-1794322927427537-split-hop-staging-cohort-profiles/` at `1b55dc26b65c`</sub>

### Admit the WARP daemon tunnel socket in the namespace relay-owner check

The WARP cohort deploys: `namespace.py refresh` is no longer refused with `foreign-relay-owner` because of the vendor daemon's own underlay socket on the namespace relay address. Found on the 2026-11-24/25 staging run at revision 60a371e4b; it blocks step ANS-1795358069969748 of ANS-1795357817411977.

Done when:

- In the WARP namespace the socket-owner admission accepts a root-owned UDP socket on the relay address that is connected to a peer other than the host side of the namespace link.
- A non-root owner, an unconnected socket, a socket connected to the host side of the link and a socket with an unreadable peer stay refused with `foreign-relay-owner`; the host check does not change.
- `tests/unit/test_transport_egress_kernel.py` covers the admitted and the refused cases and passes; `make check` passes.
- A separately authorized staging rerun of the WARP cohort shows the refresh admitted and tunnel traffic passing after it.

<sub>was `SCR-1795584057908911` · bug · priority medium · risk high · history: `openspec/changes/scr-1795584057908911-warp-namespace-daemon-socket-owner/` at `1b55dc26b65c`</sub>

### Bound the capabilities of the transport generation controller

`ripdpi-transport-generation.service` keeps only the root capabilities that its operations need, so a defect in the controller cannot use the rest, and frontend control and recovery still work. Follow-up of the fleet audit change `ANS-1795163654691828`, which declined the bound because a wrong set stops every frontend and only native lanes can prove it.

Done when:

- The rendered unit has a `CapabilityBoundingSet`, and the role note gives the operation that needs each listed capability.
- The native transport lanes and full-stack Molecule pass with the bounded unit.
- A disposable staging node recovers all frontends after a reboot and refreshes the WARP namespace under the bound, with no capability error in the journal.

<sub>was `SEC-1795260338347014` · feature · priority medium · risk high · history: `openspec/changes/sec-1795260338347014-transport-generation-capability-bound/` at `1b55dc26b65c`</sub>

### Define client field-report v1 and ripdpi-bundle v3 contracts

This repository is the canonical source of the client-field-report v1 schema and the ripdpi-bundle v3 schema, with golden and negative fixtures and validator coverage. Bundle v3 replaces v2.

Done when:

- `contract/client-field-report.schema.json` v1 validates the golden report and rejects every negative fixture.
- `contract/ripdpi-bundle.schema.json` has `schema_version` const 3 and rejects v2 documents.
- `scripts/validate-bundle.py` and a new report validator cover both schemas; `docs/reference/ripdpi-bundle.md` documents v3 and names the v2 break.
- Counterpart RIPDPI R2 can vendor the schemas and fixtures unchanged.

<sub>was `SCR-1795085709140075` · feature · priority medium · risk high · history: `openspec/changes/scr-1795085709140075-field-contracts-d1/` at `1b55dc26b65c`</sub>

### Deliver AWG range and signature profiles across server and client

Deliver header ranges and signature packets from the server authority to the Android AWG engine without loss.

Done when:

- One strict profile controls schema, validation, render, export, import, and cohort identity.
- Real upstream peer traffic proves the supported range and signature parameters.
- Malformed or unsupported profiles fail before publication; S3/S4 remain zero.
- Local source gates and exact-head hosted checks pass before merge.
- Physical arm64, constrained path, and fleet rollout remain explicitly unverified until observed; source proof cannot close those observations.

<sub>was `ANS-1792776076428131` · feature · priority medium · risk high · related: `po4yka/RIPDPI#TRN-1792776081374051` · history: `openspec/changes/awg-range-signature-profile/` at `1b55dc26b65c`</sub>

### Deliver bounded XHTTP pools with payload-verified TCP reserves

Deliver the bounded stream-up XHTTP profile to RIPDPI and retain payload-verified TCP reserves when a UDP path fails.

Done when:

- Export the complete typed pool profile for primary and alternate XHTTP endpoints; reject unsupported modes and invalid tuning.
- Import, persist and apply the emitted pool in the paired client without loss. Parallel sessions share the endpoint pool and respect its connection limit.
- Prefer a TCP reserve after an active UDP path fails payload verification. Preserve recovery thresholds, cooldown, bounded retries and the encrypted selection when every path fails.
- Observe exporter regression tests, paired client tests, independent review and the required local gate. Record hosted CI separately.
- Use synthetic fixtures only. Deployment, real credentials, physical-device acceptance and filtered-network acceptance are outside this change.

<sub>was `XRY-1793635470456809` · feature · priority medium · risk high · related: `po4yka/RIPDPI#TRN-1793634968382224` · history: `openspec/changes/xhttp-payload-tcp-reserve/` at `1b55dc26b65c`</sub>

### Encrypt node-side destination DNS resolution

An observer on the VPS uplink sees no plaintext DNS from the host's own lookups when systemd-resolved is present: baseline installs a strict DNS-over-TLS drop-in with explicit servers and a fail-closed proof, and strict egress admits TCP/853. Recipient destination resolution is owned by SEC-1793428673775693 (loopback forwarder on the direct gateway); this task closes the host-side gap it left out of scope. DNS-Morph's port-53 ownership and the deferred stub restoration stay unchanged.

Done when:

- Baseline installs the strict DoT drop-in only where resolved exists, restarts resolved through the existing transition task, proves one lookup, and withdraws the drop-in with a categorical failure when the proof fails.
- Strict egress admits TCP/853; snapshot goldens reflect it.
- The resolver round-trip tests, the runtime-audit resolver cases and the firewall egress tests pass; `make snapshot-check` passes.

<sub>was `SEC-1793428979810694` · feature · priority medium · risk high · history: `openspec/changes/sec-1793428979810694-encrypt-node-side-destination-dns-resolution/` at `1b55dc26b65c`</sub>

### Enforce observability retention and prove Telegram alert delivery

Retention is documented and enforced for Prometheus, the vmagent queue, logs and field reports, and Telegram alert delivery is proven by a receipt.

Done when:

- One reference table lists the retention of every observability data class and each value is enforced by rendered configuration.
- A test or check fails when a retention value is missing or unbounded.
- A real Telegram delivery receipt for a test alert is recorded after explicit operator authorization.
- Field-report data has no raw retention; only aggregates live in Prometheus under its retention.

<sub>was `MON-1795086847564764` · feature · priority medium · risk high · history: `openspec/changes/mon-1795086847564764-observability-retention-delivery-d6/` at `1b55dc26b65c`</sub>

### Fix protocol policy and capacity failures from the P2 audit

Keep transport policy consistent across runtime, export, rotation and routing. Keep device operations and UDP sessions available under repeated use.

<sub>was `SCR-1797058689734391` · bug · priority medium · risk high · history: `openspec/changes/scr-1797058689734391-fix-p2-audit-failures/` at `1b55dc26b65c`</sub>

### Generate a unique self-updating public site for each operator

Each operator publishes a public site (REALITY self-steal and nginx-xhttp) whose text, theme and assets come from no shared source, and the node publishes new articles on a schedule without a deploy.

Done when:

- `make public-site-new`, `public-site-build`, `public-site-check` and `public-site-status` create, build, admit and report a site bundle on the controller without network access.
- The check refuses the bundled pages under another origin, a reused bundled asset and a bundle similar to a named peer; a production deploy and dry run refuse the same bundle in preflight.
- A hardened node timer serves the generation that the schedule selects; an unpublished article answers with the site 404; a recreated node serves byte-identical pages.
- A vhost rollback serves the previous bundle; a bundle without an archive is a static site with no publisher unit.
- `make public-site-render` is removed and both site variables name a bundle directory.
- Unit tests, snapshots and the three Molecule scenarios pass; dry-run and staging evidence is recorded in `verification.md`.

<sub>was `ANS-1795162466557355` · feature · priority medium · risk high · history: `openspec/changes/ans-1795162466557355-operator-generated-public-site/` at `1b55dc26b65c`</sub>

### Host and refresh client routing lists on the subscription plane

A delivery host refreshes client routing lists daily from operator-configured feeds and serves them, with the operator profile, through one stable INCY Autorouting link. A feed update that fails admission never reaches clients.

Done when:

- `nginx_xhttp.routing_lists` enables a daily admitted refresh; it stays off by default.
- A refused candidate leaves the served generation unchanged.
- Only the five client files are served under `/routing/<token>/`.
- Disabling retires only owned runtime and preserves unit masks.
- A client imports the Autorouting link on a deployed host and receives a later list update.

<sub>was `ANS-1794214330785468` · feature · priority medium · risk high · history: `openspec/changes/ans-1794214330785468-client-routing-lists/` at `1b55dc26b65c`</sub>

### Let AmneziaWG use separate IPv4 and IPv6 uplinks

AmneziaWG runs on providers that attach IPv6 to a separate interface, such as UpCloud (`eth0` IPv4, `eth1` IPv6), with forwarding and NAT pinned per address family to an explicitly named IPv6 uplink, while hosts without that setting keep today's ruleset.

Done when:

- `firewall_awg_uplink6_interface` is explicit, validated and never fact-inferred.
- The uplink checker admits IPv4 and IPv6 on their own interfaces and refuses a missing family.
- Split-mode forward and NAT rules pin each family to its uplink and pass `nft -c`; empty or equal values keep the snapshots unchanged.
- An independent security review of the patch reports no unresolved defect.

<sub>was `ANS-1794396376228431` · feature · priority medium · risk high · history: `openspec/changes/ans-1794396376228431-awg-split-family-uplinks/` at `1b55dc26b65c`</sub>

### Make split-hop ingress flows fail fast after the tunnel stops

When the split-hop tunnel on Node A stops, device flows and local frontend connections that the policy sends to Node B fail at once with an error instead of a timeout, and still never leave through the direct uplink. Follow-up of the fleet audit change `ANS-1795163654691828`, which declined this fix because it changes the ingress policy tables and needs a live pair to test.

Done when:

- With the tunnel down, a forwarded device flow gets an ICMP unreachable error and no packet leaves by the direct uplink.
- With the tunnel down, a marked frontend `connect` fails within one second.
- Retirement removes the split-hop rule, table content and reject rule.
- A disposable Node A and Node B pair shows all three.

<sub>was `ANS-1795260057878312` · feature · priority medium · risk high · history: `openspec/changes/ans-1795260057878312-split-hop-ingress-fail-closed-teardown/` at `1b55dc26b65c`</sub>

### Make Telegram alert messages readable and actionable

Telegram alert messages show what failed, where, since when and what to check first.

Done when:

- Primary alerts are valid Telegram HTML with readable times and a link to the exact runbook section.
- Every alert rule has an action and an anchored runbook section.
- A Kuma HTML template and monitor descriptions are documented.
- Local checks pass. Deployment and real Telegram delivery need separate authorization.

<sub>was `MON-1794126016474351` · feature · priority medium · risk standard · history: `openspec/changes/mon-1794126016474351-telegram-alert-messages/` at `1b55dc26b65c`</sub>

### Move SOPS and age recipients to hybrid ML-KEM-768 with X25519

Every SOPS document and age file of the operator kit, the ops repository and CI is encrypted to one hybrid ML-KEM-768 with X25519 recipient, with a new data key. This is the first gap in the ranking of `docs/research/pq-key-agreement-inventory-2026-12.md`: the longest-lived ciphertext, and it protects every other secret.

All six steps ran by 2026-12-14 with operator authorization, and the local operator kit holds their receipts. The detectors, validators and mixed-recipient check are merged. The kit and ops documents are hybrid-only with new data keys, and the CI identity is hybrid. The secrets in pre-move classical copies are rotated and deployed. The classical seals, archives, identity and rollback copies are deleted, and the off-site kit seal is hybrid. Two gaps keep the kit-audit criterion open. First, the Kuma recovery identity is a new classical X25519 identity: the monitoring host's age 1.1.1 cannot encrypt to a hybrid recipient, and `observability_kuma` uses the host package. Second, ten runtime logs in the kit keep X25519 stanzas that no remaining identity decrypts; delete them. The Ed25519 operator and staging SSH keys are not rotated by owner decision, because this adversary recovers an Ed25519 key from its public key.

Done when:

- Gitleaks, the user-data policy, the operator kit scanner and `vpnd doctor` detect an `AGE-SECRET-KEY-PQ-1` key, before any hybrid key exists outside tests.
- The eight recipient validators accept a well-formed `age1pq1` recipient and refuse a malformed one.
- A check refuses a SOPS rule or document that mixes hybrid and classical age recipients.
- A kit audit, without decryption, reports zero X25519 recipients and zero X25519 stanzas, and every SOPS document has a new data key.
- The CI identity is hybrid, and a credentialed dry run passes with it.
- The secrets held in classical copies made before the move are rotated.

<sub>was `SCT-1796295524389433` · feature · priority medium · risk high · history: `openspec/changes/sct-1796295524389433-pq-sops-age-hybrid-recipients/` at `1b55dc26b65c`</sub>

### Package operator scripts and share safe file and HTTP primitives

Operator code in `scripts/` imports shared code by name from `scripts/opslib/`, and a private write goes through `write_private` or `create_private`. `tests/unit/test_script_package_ratchet.py` refuses a new dynamic import or private-write copy; `tests/script-package-baseline.json` holds the remaining count for each file. Every entry-point path, Make target, option, output and exit code stays the same.

What is left:

- `bootstrap-tailnet.py` still loads `deploy-controller.py` for its SSH and Ansible environment functions, and `staging-tailnet-recovery.py`, `inspect-tailnet-bootstrap.py` and `render-console-bootstrap.py` load `bootstrap-tailnet.py`.
- `protocol-liveness.py`, `observability-contract.py`, `validate-secrets.py`, `tailnet-network-promotion.py` and `vultr-staging-cleanup-guard.py` are loaded by path from other scripts.
- These writers keep their own code, because a check or a marker sits inside the write: `fleet_rotation.py` (pending marker), `recovery_io.py`, `operator_maintenance_io.py`, `retire-unbound-staging-client.py`, `setup_yubikey_age.py`, `private_client_artifact.py`, `opslib/naive_client.py` and `tailnet-network-executor.py` (cleans its own temporary names).

Done when:

- Each script in the first two groups has its functions in `opslib` and a thin entry point at the same path.
- The baseline holds only files that load a script outside the checkout, or a writer from the third group.
- No file that runs outside the checkout imports the package.

<sub>was `SCR-1796032247444463` · chore · priority medium · risk standard · history: `openspec/changes/scr-1796032247444463-package-operator-scripts-safe-io/` at `1b55dc26b65c`</sub>

### Provision the disposable liveness executor with sentinel runtimes

The disposable liveness executor can carry every runtime its four-profile staging sentinel verifies: pinned sing-box and Xray, and the immutable offline-built AWG toolchain. One Make target installs them into the exact live executor and prints the `expected_runtime` for the predeployment liveness configuration. Executor preparation no longer depends on the operator's umask.

Done when:

- `make provision-disposable-liveness-runtime` succeeds against a live executor and prints `sing_box`, `xray`, `awg` and `awg_toolchain` observed inside it.
- Engine archives are verified against pinned digests before reaching the executor; the amd64 pins equal the CI pins; AWG sources are the role's commit pins.
- `make prepare-disposable-liveness` succeeds under umask 022.
- Tests cover pins, archive extraction, the vendor archive against the real offline builder, and the umask behaviour.

<sub>was `SCR-1794387120415327` · feature · priority medium · risk standard · history: `openspec/changes/scr-1794387120415327-disposable-executor-sentinel-runtime/` at `1b55dc26b65c`</sub>

### Remove disposable CI servers that outlived their run

A disposable CI server whose own run could not destroy it (lost runner, stopped cleanup step) is removed by a scheduled, fail-closed sweep instead of staying paid until a person notices it.

Done when:

- A daily and manually dispatched workflow in the `ci-real-deploy` environment selects only servers with the exact disposable CI identity that are older than four hours, and removes them with their attached disks.
- Any listing, shape or creation-time error, or a partial CI identity, deletes nothing and fails the job; non-CI servers are never selected.
- The job reports removed and failed CI environment names and fails when a leftover cannot be removed.
- Fake-API tests cover fresh, old, non-CI and listing-failure cases.

<sub>was `CIC-1796032420749051` · feature · priority medium · risk high · history: `openspec/changes/cic-1796032420749051-ci-disposable-orphan-sweep/` at `1b55dc26b65c`</sub>

### Get the first completed weekly live deploy

The run history of `real-vps-deploy` shows no evidence of an executed deploy step: every successful run up to 2026-08-31 skipped it or ended within seconds, and later scheduled runs waited for approval. The daily sweep has no executed run either. The unattended schedule is ready in source and off until the owner completes [its setup](how-to/ci-real-deploy.md#unattended-weekly-schedule).

Done when:

- `make check-ci-deploy-gate` confirms both environments.
- One scheduled `real-vps-deploy` run completes the deploy step on Debian 13, and `real-vps-deploy-freshness` passes.

### Retire a refused-onboarding partial staging state through unbound retirement

A disposable staging run whose onboarding refused after finalization wrote its authority, liveness config and executor manifest copy retires through `make retire-unbound-staging-client` and `make retire-unbound-staging-executor` after verified provider absence, with no hand-moved files and no fabricated binding.

Done when:

- The exact refused-onboarding prefix retires both client and prepared executor; the partial outputs stay in place and their digests are in the journaled request.
- A binding, registry, pending registry, promotion config, profile assignment record, a gap in the write order or foreign content refuses with `retirement-bound` before any mutation.
- A changed partial output refuses resume; nothing is published from a changed request.
- The runbook, cleanup skill and design notes describe the path; `make check` passes.

<sub>was `OPS-1795351418267220` · bug · priority medium · risk high · history: `openspec/changes/ops-1795351418267220-retire-refused-onboarding-partial-state/` at `1b55dc26b65c`</sub>

### Run plan, deploy, verify, rotate and issue from ops repository workflows

Requests run in the private ops repository. Automatic previews accept allowed fields on trusted targets. Merged read-only requests stay read-only. Approved mutations reconcile interrupted work, and CI prepares credential changes offline before reviewed deployment.

Done when:

- Request and client-artifact validators have unit tests. Exercise read-only merges, concurrent claims, failed receipts and a crash after issuance or apply.
- Authorized: staging preview, deploy and issue runs and scheduled receipts exist on `ops-receipts`.
- The cloud environment has no variables or secrets and the dispatch question is answered.
- The epic's workstation-off drill passes.

<sub>was `CIC-1795329226354380` · feature · priority medium · risk high · after: OPS-1795351496232576; TFR-1795328481774241; SEC-1795328680299474; ANS-1795328948145006; TFR-1795329107889572 · history: `openspec/changes/cic-1795329226354380-ops-repository-workflows-w7/` at `1b55dc26b65c`</sub>

### Separate reviewed Xray pins from upstream release status

Keep local pin parity independent of upstream release availability.

Done when:

- Exactly one repository pin must match the example; missing, duplicate and mismatched declarations fail.
- The current security release and compiler fix are recorded without promoting private pins or removing staging.
- Focused regressions, full source checks, and exact-head hosted checks pass.

<sub>was `XRY-1792776853872491` · bug · priority medium · risk standard · related: `po4yka/RIPDPI#TRN-1792776009699531` · history: `openspec/changes/xray-reviewed-pin-status/` at `1b55dc26b65c`</sub>

### Serve the Hysteria masquerade site from a node-local origin

A `vpn-p2-udp` node without a web frontend serves its Hysteria masquerade site from the operator site bundle published on the node, so a probe of the node address gets a site that the node hosts instead of a proxy to another host. Follow-up of the fleet audit change `ANS-1795163654691828`, which declined this part because the site bundle of `ANS-1795162466557355` owns site publication.

Done when:

- A node with a published site bundle renders the `file` masquerade type with the published directory.
- A node without a bundle keeps the proxy origin and its self-origin refusal.
- The role refuses a missing, empty or foreign-writable published tree before Hysteria restarts.
- A disposable staging node answers HTTP/3 on its UDP port and HTTPS and HTTP on TCP from the node-local site.

<sub>was `ANS-1795259263103243` · feature · priority medium · risk standard · after: Generate a unique self-updating public site for each operator · history: `openspec/changes/ans-1795259263103243-hysteria-node-local-masquerade-origin/` at `1b55dc26b65c`</sub>

### Shorten CI and local check wall time

Cut the CI critical path and the local `make check` time without removing coverage: parallel native lanes, parallel pytest workers, fresher shard balancing, fewer duplicated runs and checks.

Done when:

- Split the serial native runtime step into parallel CI jobs and run transport runtime acceptance in three groups; every native case still runs once with selected skips fatal.
- Run portable pytest with parallel workers locally and in each CI group, keeping complete disjoint shard coverage.
- Refresh the committed pytest duration profile from a verified CI artifact.
- Let a main push reuse a successful full-plan PR run for the identical tree; any uncertainty keeps full CI.
- Select native lanes for a `tests/unit/` change only when the changed file contains native tests.
- Remove duplicated work from `make check` and let its independent parts run under `make -j`.
- Drop the Intel macOS vpnd runners and share one restic repository build across restore completeness cases.
- Observe hosted CI passing on the PR and compare wall time with the 61-minute median baseline.

<sub>was `CIC-1792830107469586` · chore · priority medium · risk standard · history: `docs/tasks/issues/faster-ci-and-local-checks.md`, `docs/tasks/work/CIC-1792830107469586.md` at `1b55dc26b65c`</sub>

### Tolerate a slow operator channel during deploy

A short stall of the operator channel no longer fails an Ansible task during a deploy, and a deploy over a lossy, slow or unmeasured Tailnet management route refuses before that node changes instead of failing inside the protected transaction.

Done when:

- The shared Ansible SSH master uses `ServerAliveInterval=15`, `ServerAliveCountMax=20` (8 until `SCR-1795774108061951`) and `ConnectionAttempts=3`; readiness, recovery and fresh lockout proofs keep the strict single-attempt command.
- Controller-driven playbook hosts get `ansible_ssh_timeout=90` and no Ansible SSH retries.
- A deploy to a Tailnet address refuses with `management-route-lossy`, `management-route-slow` or `management-route-unmeasured` before the source recheck and playbook; since `SCR-1795774108061951` a dry-run is probed the same way, and the CI handoff run and other transports are not probed.
- `tests/unit/test_deploy_controller.py` covers the options, the timeout and every gate decision, and `docs/how-to/deploy.md` documents the refusals.

<sub>was `SCR-1795082568279731` · feature · priority medium · risk high · history: `openspec/changes/scr-1795082568279731-deploy-slow-channel-tolerance/` at `1b55dc26b65c`</sub>

## Awaiting acceptance

Source is merged and the living spec describes it; the remaining step is live, CI or artifact acceptance.

### Close operations-role gaps from the 2026-11-20 fleet audit

A wedged transport on any production node is recovered by the local watchdog without a restart of a transport that still serves clients, a backup or restore failure becomes visible within one drill cadence, and routine maintenance (security upgrades, the host audit, Tailscale logging) neither interrupts all nodes in one window nor sends node data to a vendor. Source: the read-only repository and live-node audit of 2026-11-20.

Source is merged and the spec is updated. Open acceptance: remote_ci, dry_run, live.

Done when:

- The `vpn-p1-web` and `vpn-p2-udp` profiles enable the watchdog; a failed StatsService query alone requests no recovery; recovery stops after `kicks_per_outage_max` attempts in one outage; the unit has memory and CPU limits.
- The backup and restore-drill units have a start deadline, and the backup script syncs nothing when the remote path holds a different restic repository.
- The restore drill runs weekly; `make inspect` and the health adapter default treat restore evidence as stale after 15 days, and a 14-day-old drill is not stale.
- The inspection report states whether a reboot is pending, and the unattended-upgrade timer has a fixed per-host delay.
- tailscaled has log upload disabled, the Lynis collector disables the online version test, and runtime activation refuses after a bounded lock wait.
- A Tailscale version pin, a new offsite directory name, a Telegram relay proxy path and a pending-reboot metric stay out of scope.

<sub>was `OPS-1795165613781138` · bug · priority high · risk high · history: `openspec/changes/ops-1795165613781138-ops-roles-live-audit-repairs/` at `1b55dc26b65c`</sub>

### Enforce security boundaries found in deployment audit

Ensure that deployment accepts only explicit management, credential and firewall authority.

Source is merged and the spec is updated. Open acceptance: remote_ci.

Done when:

- Protect Tailnet SSH and select the Xray source IP for policy enforcement.
- Keep transport candidate data out of Ansible output and suppress backend error pages.
- Reject public placeholders, invalid secret types and missing Salamander passwords.
- Refuse provider plans with missing ingress safeguards or unreliable selectors.

<sub>was `SEC-1795866391476569` · bug · priority high · risk high · history: `openspec/changes/harden-audit-security-boundaries/` at `1b55dc26b65c`</sub>

### Give each node one TLS identity and an operator-owned decoy

A production address presents one TLS identity, or the operator recorded why not. No production node serves decoy bytes that this repository publishes. Port 80 behaves like the decoy site. Source: the 2026-11-15 repository audit.

Source is merged and the spec is updated. Open acceptance: staging, live.

Done when:

- The self-steal role publishes the site from `reality_self_steal_public_site_dir` and refuses production when it is empty.
- The REALITY target validator reports `target_network` as `same_asn`, `different_asn`, `unknown` or `not_applicable` from `NODE_ADDRESS` and prints no name, address or ASN number.
- Production preflight refuses a borrowed REALITY target beside Hysteria or nginx-xhttp on the same address, and a target recorded as `reality_target_network: different_asn`, unless `tls_identity_exception` holds a reason. It contacts no lookup service.
- Port 80 sends no redirect to a port other than 443 and answers an unknown Host with the decoy 404 page.

<sub>was `XRY-1794729068388916` · bug · priority high · risk high · history: `openspec/changes/xry-1794729068388916-single-tls-identity-and-decoy/` at `1b55dc26b65c`</sub>

### Harden REALITY admission and repair client delivery defects

P0 REALITY nodes bound the client time window. Production Xray acquisition admits only reviewed pins. Probes, share URIs and bundle topology describe the recipient path that devices use. New XHTTP paths are unguessable, and the published example path is refused.

Source is merged and the spec is updated. Open acceptance: dry_run, staging, live, client, artifact.

Done when:

- Every requirement in [the REALITY admission and delivery spec](specs/security/reality-admission-delivery-integrity.md) has passing local evidence.
- `make check` and PR CI pass on the head SHA.
- Dry-run, staging, live and client evidence are recorded after an authorized deploy.

<sub>was `SEC-1793385377599445` · feature · priority high · risk high · history: `openspec/changes/sec-1793385377599445-reality-admission-delivery-repairs/` at `1b55dc26b65c`</sub>

### Keep revoked devices revoked and bind secret delivery to pinned hosts

A revoked device credential stays unusable across rollback and share bundles. Device payloads go only to hosts with a pinned identity. Removing a secrets recipient ends that recipient's access to later versions. Source: the 2026-11-15 repository audit. `SEC-1794287701595900` owns the first-contact host-key pin that this work uses.

Source is merged and the spec is updated. Open acceptance: dry_run, staging, live.

Done when:

- The `config` rollback refuses a previous configuration that holds a client identity absent from the accepted configuration.
- A request for a revoked token's share bundle returns the same response as an unknown token, in the normal and the retained-publisher flow, and a revoked token gets no new bundle. Bundles that are not revoked are kept.
- `scripts/issue_sub_token.py` sends nothing when the subscription host key is not pinned, and ignores a permissive user SSH configuration.
- A mirror with a remote source refuses to install without a host-key secret, and the internet-facing service user cannot read the mirror key, the pinned host key or the backup password; the published payload is still owned by the service user.
- `scripts/rotate-secrets.sh` leaves the file with a new data key, or unchanged when the rotation fails.

<sub>was `SEC-1794728936979277` · bug · priority high · risk high · history: `openspec/changes/sec-1794728936979277-revocation-and-pinned-delivery/` at `1b55dc26b65c`</sub>

### Randomise the AmneziaWG wire shape and listen port per instance

Every production AmneziaWG instance has generated junk, padding and port values that this repository does not publish, and no header value that is a WireGuard message type. Source: the 2026-11-15 repository audit. `TST-1792263206120096` owns the transport-message padding question and `ANS-1792776076428131` owns header ranges.

Source is merged and the spec is updated. Open acceptance: staging, client.

Done when:

- Instance creation writes generated `jc`, `jmin`, `jmax`, `s1` and `s2` values that satisfy the existing parameter relationships.
- Every secrets document must state the five values; strict validation and transport admission refuse a production instance that has the committed example value set, and a staging document with that set still validates.
- On production the AmneziaWG role refuses any header value from 1 to 4 without a recorded measurement.
- Production validation refuses the WireGuard default port, and the provider legacy listener list opens no AmneziaWG port.

<sub>was `ANS-1794729221714172` · bug · priority high · risk high · history: `openspec/changes/ans-1794729221714172-awg-per-instance-wire-shape/` at `1b55dc26b65c`</sub>

### Stop nodes and operator tools from disclosing node addresses

No default sends a node address or hostname to a third-party service, a cleartext lookup, the Git worktree or a tracked file. Source: the 2026-11-15 repository audit.

Source is merged and the spec is updated. Open acceptance: live.

Done when:

- A host deployed with default variables sends no notification to a public service, and production refuses that service as a destination.
- Alerts name the node by alias, and no notification token or topic is in a process argument list.
- The scheduled burn check contacts no third-party probe service and sends no UDP probe; both need an explicit option on a manual run.
- Scheduled reputation and ASN lookups send the node address only over an encrypted transport and fail closed without one.
- The probing summary writes its report outside the repository with mode `0600` and no address in the file name.
- A unit test fails when a tracked text file contains a globally routable address that is not in the committed allowed list.

<sub>was `SEC-1794728606515594` · bug · priority high · risk high · history: `openspec/changes/sec-1794728606515594-node-address-disclosure/` at `1b55dc26b65c`</sub>

### Stop the daily Xray restart from log rotation and tighten Xray runtime settings

Daily log rotation no longer restarts Xray, so client sessions on the TCP nodes survive midnight and the nodes do not drop together. Xray sniffing is routing-only, the 4 KB per-connection buffer override is removed, and the Xray unit gains the missing sandbox options and a file limit below the host `fs.file-max`.

Source is merged and the spec is updated. Open acceptance: local, remote_ci, dry_run, live.

Done when:

- The rendered Xray rotation policy uses `copytruncate` and contains no rotation script on any profile; a unit test fails if one returns.
- The native rotation lanes show an unchanged Xray `MainPID`, a rotated copy and working authenticated traffic after a forced rotation.
- Both sniffing blocks set `routeOnly: true`; `policy.levels.0` has no `bufferSize`.
- The Xray unit sets `ProtectProc=invisible`, `PrivateDevices`, `ProtectClock`, `ProtectKernelLogs`, `ProtectHostname`, `UMask=0077` and a `LimitNOFILE` below `fs.file-max`.
- After the next deploy, the Xray start time on each node does not move across a daily rotation.

<sub>was `ANS-1795163234714653` · bug · priority high · risk high · history: `openspec/changes/ans-1795163234714653-xray-rotation-without-restart/` at `1b55dc26b65c`</sub>

### Unify device issuance refresh and complete revocation

Provide one resumable operator workflow that issues usable per-device access, refreshes all active grants, and revokes every matching protocol identity and published grant across the complete declared fleet.

Source is merged and the spec is updated. Open acceptance: dry_run, live, client.

Done when:

- Issue enabled protocol credentials and a usable private recipient artifact, preserving unrelated users and native server identities.
- Refresh all active grants without changing their URLs, formats or expiries.
- Revoke retained credentials on former nodes and disabled variants, then prove old native access denial and running HTTP revocation policy.
- Resume exact encrypted intent after uncertain local, remote and publication acknowledgements without regenerating identity or overwriting independent work.
- Observe portable and real isolated native checks, independent review, protected PR integration and exact-main CI. Source tests do not establish live fleet or physical-device acceptance; incomplete or refusal-only results remain open.

<sub>was `OPS-1792679812321846` · feature · priority high · risk high · history: `openspec/changes/device-lifecycle/` at `1b55dc26b65c`</sub>

### Add daily dependency and image security checks with notifications

Detect new advisories in unchanged dependencies and pinned images each day, notify the owner through GitHub, and extend the explicit host audit with private systemd isolation diagnostics.

Source is merged and the spec is updated. Open acceptance: local, remote_ci, artifact.

Done when:

- Daily and manual scans cover Python, npm (including development dependencies), Go and the complete existing image inventory, with no weakened image gate.
- New or changed findings and failed/incomplete scans create or update an owner-assigned issue; unchanged results are quiet and only complete clean recovery closes the issue.
- The explicit audit records analyzer return code, stdout and errors at 0640; failures are non-blocking and check mode creates no collection evidence.
- Behavior regressions, workflow checks, the local gate and independent review are recorded. Fixtures are not described as hosted delivery or live proof.
- Cloudflare, SSH configuration, credentials and transport deployment remain outside scope. The owner later approved source publication and the separate report-only audit on the three existing VPN nodes.

<sub>was `SEC-1793770690402026` · feature · priority medium · risk standard · history: `openspec/changes/daily-security-checks/` at `1b55dc26b65c`</sub>

### Check a new node address from a filtered-side vantage before bundle admission

A new node address is checked for TCP and TLS reachability from a filtered-side vantage before any bundle publishes it. A node whose /24 block is already unreachable is refused and recreated with a new address. No liveness decision relies on ICMP alone.

Source is merged and the spec is updated. Open acceptance: local, staging.

Done when:

- A new node is admitted to a bundle only after a TCP and TLS check of its listener from at least one filtered-side vantage passes.
- A node whose /24 block fails the check is refused with an operator message that says to recreate the node.
- Missing vantage or missing result refuses admission; it never passes silently.
- An ICMP result is never the only evidence for admission, liveness or burn decisions.

<sub>was `OPS-1795704918170150` · feature · priority medium · risk standard · history: `openspec/changes/ops-1795704918170150-pre-admission-address-check/` at `1b55dc26b65c`</sub>

### Close baseline hardening gaps from the live fleet audit

Managed VPN nodes close the host-hardening gaps that the 2026-11-16 live fleet audit found: IPv6 redirect acceptance, runtime kernel replacement, an unhardened BPF JIT, a usable root password, unused distribution services, and a journal budget that cannot hold the configured retention.

Source is merged and the spec is updated. Open acceptance: final acceptance record.

Done when:

- The baseline sysctl policy refuses IPv6 redirects, disables kexec image loading and hardens the BPF JIT; a host that cannot apply one of these keys fails convergence.
- The root account has a locked password after convergence, and key-based operator access is unchanged.
- `modemmanager`, `apport`, `open-vm-tools` and `snapd` are absent after convergence.
- The journal size budget is 1G with the 14-day retention unchanged.
- Tailscale update policy, nginx sandboxing, observer parity and live-only actions stay out of scope.

<sub>was `SEC-1794807596362904` · bug · priority medium · risk high · history: `openspec/changes/sec-1794807596362904-baseline-live-audit-hardening/` at `1b55dc26b65c`</sub>

### Detect network blocks from sentinel and client-report divergence

An alert says a protocol is blocked in a network (ASN) when the sentinel reports healthy but client failures spike for that ASN, and it outputs a rotation hint for the fleet-rotate PLAN; the operator still decides.

Source is merged and the spec is updated. Open acceptance: remote_ci, staging, client.

Done when:

- Alert "blocked in network" fires for the divergence and not when the sentinel is also down.
- The alert annotation carries protocol, ASN, country, failure stage mix and a rotation hint text.
- The hint is output for `scripts/fleet-rotate.sh` PLAN mode and never executes rotation.
- promtool tests cover firing, non-firing and low-sample cases.

<sub>was `MON-1795086646495369` · feature · priority medium · risk high · after: Ingest opt-in client field reports into bounded Prometheus metrics; Export continuous per-protocol authenticated probe and aggregate peer metrics · history: `openspec/changes/mon-1795086646495369-network-block-detection-d5/` at `1b55dc26b65c`</sub>

### Export continuous per-protocol authenticated probe and aggregate peer metrics

Sentinel and probe-matrix authenticated probes for VLESS+REALITY, XHTTP, Hysteria2 and AmneziaWG run continuously and export per-protocol Prometheus metrics, and aggregate (not per-user) exporters exist for AmneziaWG and Hysteria2.

Source is merged and the spec is updated. Open acceptance: remote_ci, dry_run, staging.

Done when:

- Each of the four protocols has a continuous probe success gauge and latency metric with the labels protocol, node and vantage only.
- An AmneziaWG exporter reports the count of peers with a fresh handshake, never per-peer series.
- A Hysteria2 exporter reports aggregate traffic and connection counts from the traffic API, never per-user series.
- Metrics are in the metric manifest and the existing observability tests pass.

<sub>was `MON-1795086175387484` · feature · priority medium · risk high · history: `openspec/changes/mon-1795086175387484-continuous-protocol-probes-d3/` at `1b55dc26b65c`</sub>

### Gate the UpCloud edge firewall, collector ingest and CI runner lane

A server without a provider edge firewall, an unbounded push to the collector, a second self-hosted workflow and a hook in the agent settings are each refused by a check in the tree. Source: the 2026-11-15 repository audit.

Source is merged and the spec is updated. Open acceptance: dry_run, live.

Done when:

- The plan policy denies a plan that changes resources while an existing UpCloud server keeps the provider firewall off, and a server on another provider with no attached firewall; it allows first creation, promotion, the completion of an interrupted first apply and a plan with no resource change.
- The collector relay drops metric names and labels outside the sender's allowed set and drops unique series over the hourly limit of the whole relay (one budget for each enrolled node) while it stores series that other nodes already send.
- A unit test fails when a second workflow uses the self-hosted label, the configuration command plans a change for a weaker live fork approval setting and fails the apply readback while it differs, and the image publish workflows run on push only for `main`.
- A unit test fails when the tracked agent settings file has a `hooks` key or a shell allow entry.

<sub>was `SEC-1794729384681094` · bug · priority medium · risk high · history: `openspec/changes/sec-1794729384681094-edge-ingest-and-runner-gates/` at `1b55dc26b65c`</sub>

### Generate ripdpi-bundle v3 with endpoint health and field-report config

`scripts/emit-bundle.sh` emits ripdpi-bundle v3 with per-endpoint health derived from protocol-liveness quorum, a `field_report` block, and a cohort token with a defined rotation.

Source is merged and the spec is updated. Open acceptance: remote_ci, dry_run, client, artifact.

Done when:

- The generated bundle validates against the v3 schema from D1 and v2 output is no longer produced.
- Endpoint `health` reflects the protocol-liveness quorum; absent or stale input yields `unknown`, never `healthy`.
- `field_report.cohort_token` is shared per cohort, not per device, and rotates by an operator command that keeps the previous token valid for D2 for a bounded overlap.
- `max_reports_per_day` and `endpoint` come from configuration.

<sub>was `SCR-1795086521848661` · feature · priority medium · risk high · after: Define client field-report v1 and ripdpi-bundle v3 contracts; Export continuous per-protocol authenticated probe and aggregate peer metrics · related: `po4yka/RIPDPI#DGN-1795704789266331` · history: `openspec/changes/scr-1795086521848661-bundle-v3-generation-d4/` at `1b55dc26b65c`</sub>

### Ingest opt-in client field reports into bounded Prometheus metrics

The subscription host accepts anonymous client field reports on one POST endpoint, validates and rate-limits them, and aggregates them into Prometheus metrics with bounded labels and alerts on failure rate by protocol and network.

Source is merged and the spec is updated. Open acceptance: remote_ci, dry_run, staging.

Done when:

- POST accepts a schema-valid report with a valid `cohort_token` and rejects invalid schema, bad token, oversize body and over-limit rate with distinct status codes.
- No request log line contains a client IP beyond the existing categorical log policy.
- Metrics use only the labels protocol, failure_stage, network (top-N else "other"), country and server_ref.
- Alert rules fire on failure rate by protocol and network and pass promtool tests.
- The security-review skill checklist is recorded in verification.

<sub>was `SEC-1795086333272606` · feature · priority medium · risk high · after: Define client field-report v1 and ripdpi-bundle v3 contracts · related: `po4yka/RIPDPI#DGN-1795085498592630` · history: `openspec/changes/sec-1795086333272606-field-report-ingest-d2/` at `1b55dc26b65c`</sub>

### Point the nginx 403 detectors at the decoy vhost logs

The watchdog `nginx_403_spike` class and `scripts/probing-summary-remote.py` count HTTP 403 responses from the access logs the decoy vhosts write (`vpn-xhttp.access.log`, `vpn-xhttp-fallback.access.log`, `reality-self-steal.access.log`). Today both read nginx's stock `/var/log/nginx/access.log`, which the role-managed vhosts never write to because each declares its own `access_log`, so a probe burst against the decoy is never counted. Follow-up recorded by `SEC-1793428368283759`.

Source is merged and the spec is updated. Open acceptance: remote_ci.

Done when:

- The rendered watchdog pipeline, run over temporary files, counts 403 lines across the three vhost logs, reports 0 for lines in the stock log, tolerates an absent file, and keeps the `nginx_403_spike` name and threshold.
- The aggregator counts 403/444 lines across the same files in a unit test over a temporary directory.
- Watchdog golden refreshed and reviewed; `make molecule-test ROLE=watchdog`, the touched unit tests and `make check` pass; CI is green at the pull-request head.

<sub>was `MON-1793445381777509` · bug · priority medium · risk standard · history: `openspec/changes/mon-1793445381777509-point-the-nginx-403-detectors-at-the-decoy-vhost-logs/` at `1b55dc26b65c`</sub>

### Prepare a cloud liveness sentinel through an Ansible role

A permanent cloud node can be prepared as a protocol-liveness sentinel through an Ansible role that installs the pinned engines and AWG toolchain into role-owned paths and publishes the installed `expected_runtime` pins; the long-lived split-hop Node B enables it.

Source is merged and the spec is updated. Open acceptance: remote_ci, dry_run, live, artifact.

Done when:

- Engines install only after digest and version verification into `/opt/ripdpi-liveness-sentinel/bin`; no path owned by another role is written.
- One pin file feeds the role and the disposable executor flow.
- The native probe finds the role prefix.
- The live Node B differs from the staging Node B by exactly the toggle and its allowlist entry.

<sub>was `ANS-1794584539221043` · feature · priority medium · risk standard · history: `openspec/changes/ans-1794584539221043-liveness-sentinel-role/` at `1b55dc26b65c`</sub>

### Publish a refreshed open-model news page on the public site

The bundled public site serves a periodically refreshed `/news.html` with open-model repositories and headlines from pinned public sources, plus new dated notes, a topic archive, a glossary and a primary-source model tracker that match the site's Chinese-model theme.

Source is merged and the spec is updated. Open acceptance: staging.

Done when:

- A hardened `model-news.timer` renders `/news.html` from the pinned sources with escaped titles and links only, drops transport vocabulary, refuses DTDs and non-HTTPS links, and keeps the last page when every source fails.
- `nginx_xhttp_model_news_enabled: false` removes the units, state, user, navigation link and sitemap entry.
- Three new notes, the archive, glossary and tracker render, appear in the update log, Atom feed and sitemap, and every tracker row cites its model repository.
- `tests/unit/test_model_news.py`, `tests/unit/test_public_site_contract.py`, `make snapshot-check` and ansible-lint pass; Molecule and staging evidence are recorded in `verification.md`.

<sub>was `ANS-1793776705651907` · feature · priority medium · risk standard · history: `openspec/changes/ans-1793776705651907-public-site-model-news/` at `1b55dc26b65c`</sub>

### Route family transport egress through the split-hop exit node

A split-hop Node A can opt in with `vpn.split_hop_family_egress` so that every family transport's recipient traffic (Xray P0/P1, Hysteria2, AmneziaWG) leaves from Node B. The client-facing address then never sources a recipient flow, which removes both the application-reported egress match and the per-IP dual-role signal for that address. Loss of the tunnel stops the traffic instead of falling back to Node A's uplink.

Source is merged and the spec is updated. Open acceptance: final acceptance record.

Done when:

- The split-hop policy marks the transport normalizer and direct gateway UIDs and forwarded AWG IPv4 originals, rejects their IPv6 and drops non-tunnel originals; the tunnel uses loose reverse-path filtering.
- The firewall forwards and NATs AWG over the tunnel in family scope and extends the shared UID guard.
- The family direct gateway resolves and dials IPv4 only; `site.yml` refuses family scope without the responder or with direct-egress transports.
- Native, unit and snapshot regressions pass; decision 0003, role notes and the pilot guide describe the scope. Live acceptance stays operator-authorized.

<sub>was `ANS-1794231660855533` · feature · priority medium · risk high · history: `openspec/changes/ans-1794231660855533-split-hop-family-egress/` at `1b55dc26b65c`</sub>

### Ship long-lived split-hop research cohorts for a live pair

Describe the observable outcome.

Source is merged and the spec is updated. Open acceptance: remote_ci, dry_run, live, client, artifact.

<sub>was `ANS-1794574965811688` · feature · priority medium · risk standard · history: `openspec/changes/ans-1794574965811688-split-hop-live-cohort-profiles/` at `1b55dc26b65c`</sub>

### Treat bootstrap key comments as metadata on Hetzner and UpCloud

Describe the observable outcome.

Source is merged and the spec is updated. Open acceptance: remote_ci.

<sub>was `TFR-1796044202640859` · bug · priority medium · risk high · history: `openspec/changes/tfr-1796044202640859-treat-bootstrap-key-comments-as-metadata-on-hetzner-and-upcloud/` at `1b55dc26b65c`</sub>

### Accept the recovery safety changes of the 2026-12-24 audit

A canary outage no longer stops a restored transport generation, a deploy checks the canary before it stops traffic, and each node refuses a secrets document that re-admits a revoked device. The ops repository template checks the pin and scans every commit, the plan summary names resources, and a sealed operator kit has a restore command.

Source is merged and the specs are updated. Open acceptance: staging, live, adoption in the ops repository.

Done when:

- On a disposable staging node with a canary that does not answer, a deploy refuses with `canary-unreachable` and the node keeps serving. With a canary that stops after the check, the previous generation is restored with `canary-unverified`.
- On the same node, a document from before a synthetic revocation refuses with `revoked-identity-readmitted`.
- The ops repository has the `content` workflow, and `content / validate` is a required status check of its default branch.
- The current offsite kit was restored into a private temporary directory with `ACTION=restore`, an identity that did not come from the working machine and the recorded `origin_sha256`.

## Next

Accepted work that is not started.

### Pin the SSH host key before first contact with a new node

The first SSH connection to a new node uses a host key that the operator already holds. An attacker on the network path cannot make the operator trust a different key, so the first deployment cannot send decrypted secrets to a host that is not the node.

Done when:

- Bootstrap readiness connects with strict host key checking against a private pin on every provider with a proven seed path, and no production path uses `accept-new`.
- A first contact with a different or missing host key refuses before any command runs on the remote host.
- A provider without a proven seed path refuses first contact unless the operator passes an explicit acknowledgement, and the run records that the first contact was unpinned.
- The host private key and the seed image stay out of Git, Terraform variables, outputs and cloud-init `user_data`.
- A disposable staging run on each supported provider shows the pinned first contact and the exact cleanup of the seed storage.

<sub>was `SEC-1794287701595900` · feature · priority high · risk high · history: `openspec/changes/sec-1794287701595900-pin-first-contact-ssh-host-key/` at `1b55dc26b65c`</sub>

### Serve the payload probe from a dedicated operator origin

A dedicated operator-owned host serves `https://<name>/__throttle_probe` with the canonical payload bytes, so the protocol-liveness promotion proof that main requires for every ordinary deploy of the production nodes can pass again.

Done when:

- The `payload_origin` Molecule scenario passes converge, idempotence and verify in CI.
- The playbook refuses a VPN host, a wrong Tailnet tag and more than one host before any change.
- The live origin returns verdict `ok` from `make probe-payload-throttle HOST=<name> UPLOAD=1`, and a cloud sentinel node receives `200 131072` from the probe URL.
- The probe URL is recorded in the private operator kit, not in Git.

<sub>was `ANS-1795975692822275` · feature · priority high · risk high · history: `openspec/changes/payload-origin-host/` at `1b55dc26b65c`</sub>

### Accept service IPv4 rotation on a disposable staging node with a refreshed client

One disposable staging node completes the full service IPv4 rotation cycle from `docs/how-to/rotate-service-ip.md` with a real client device: attach a new generation, move DNS, refresh the device, retire the old generation. This owns the dry-run, staging and client evidence that `OPS-1795856574795376` transferred when its source change closed.

Done when:

- `make dry-run` on the staging node after the first attach shows the service address unit and no server replacement (dry-run evidence).
- Plan, apply, inventory and deploy attach the new generation; the guest owns its `/32`; `make verify` and `make burn-check` pass on the new client address; the plan that retires the old generation deletes only its address resource (staging evidence).
- A real device refreshed through its unchanged subscription URL passes authenticated traffic on the new address, and its SSH and Tailnet management path stays on the primary address (client evidence).
- The disposable node and its addresses are retired afterwards through the cleanup workflow.

<sub>was `OPS-1795867688528839` · chore · priority medium · risk high · history: `openspec/changes/ops-1795867688528839-service-ip-rotation-staging-acceptance/` at `1b55dc26b65c`</sub>

### Accept the WireGuard canary only on a valid handshake response

`run_wg` in `scripts/tspu-canary.sh` sends a type-1 header followed by zero bytes and reports `pass` on any UDP reply within 3 s. It never builds a valid initiation and never checks the reply, so a middlebox echo or an unrelated datagram counts as a pass, and a dropped initiation looks the same as a wrong endpoint. The probe sends a real WireGuard handshake initiation for a dedicated canary peer and passes only on a matching handshake response, as `docs/decisions/0025-operator-script-decisions.md` already requires ("a probe fails when its canary endpoint does not return the expected response shape").

<sub>was `MON-1796397838235578` · bug · priority medium · risk standard · history: `openspec/changes/mon-1796397838235578-wireguard-canary-handshake-response/` at `1b55dc26b65c`</sub>

### Admit only REALITY targets that select X25519MLKEM768

P0 sessions use hybrid key agreement, because target validation admits only borrowed REALITY targets that select X25519MLKEM768. A client must offer that group: the pinned Xray refuses a REALITY hello without it. An authenticated REALITY session mirrors its target's group, so this needs no client field and leaves the ADR 0006 HOLD on VLESS Encryption unchanged. This is the fourth gap in the ranking of `docs/research/pq-key-agreement-inventory-2026-12.md`.

Done when:

- Target validation reports `hybrid`, `classical` or `unavailable` for each validated name, with no target name in the report.
- Admission refuses a borrowed candidate that is not `hybrid` and leaves the accepted target unchanged.
- The monitor reports an accepted target that is `classical` on two consecutive runs and changes nothing else.
- Owned self-steal targets report their group without refusal.
- The current accepted target is validated, and a hybrid candidate replaces it if it is classical.

<sub>was `XRY-1796296442092933` · feature · priority medium · risk high · history: `openspec/changes/xry-1796296442092933-pq-reality-hybrid-target/` at `1b55dc26b65c`</sub>

### Audit node public exposure as an internet-wide scanner records it

An operator-run check shows, for each node address, what an internet-wide scanner records: open ports, TLS certificate names, HTTP and SSH banners, and open-proxy behaviour. It fails on the signals that public reports tie to address blocks, so the operator removes them before a scanner indexes the address.

Done when:

- A Make target scans one exact node from the operator host and contacts no third-party lookup or scanning service.
- Every open TCP or UDP port that is not in the node's listener contract (`scripts/check-listener-contract.py`) fails the check.
- A TLS certificate whose names do not belong to the operator is reported per listener; a borrowed REALITY target is reported as a separate finding class, not a failure.
- An open HTTP or SOCKS proxy, a public SSH banner on a family node, and a default web server page fail the check.
- The report holds categories and counts, is written outside the repository with mode `0600`, and has no address in its file name.
- Unit tests drive the check against stub scan results for each finding class.

<sub>was `SEC-1796189487243148` · feature · priority medium · risk standard · history: `openspec/changes/sec-1796189487243148-node-scanner-exposure-audit/` at `1b55dc26b65c`</sub>

### Bound the spare and canary probes when no timeout tool exists

`run_timeout` in `scripts/warm-spare-watcher.sh` runs its command with no limit when neither `timeout` nor `gtimeout` exists (stock macOS). The `/dev/tcp` reachability probe can then hang on a silently dropped SYN, the cron run never ends, and overlapping runs pile up. The same wrapper is copied into `scripts/tspu-canary.sh`, `scripts/test-tls-policing.sh` and `scripts/idle-cycle-measure.sh`, and `docs/decisions/0025-operator-script-decisions.md` records the unbounded fallback as intended. One shared helper bounds the command on every platform or refuses.

<sub>was `SCR-1796397612313555` · bug · priority medium · risk standard · history: `docs/tasks/issues/shared-bounded-probe-timeout.md`, `docs/tasks/work/SCR-1796397612313555.md` at `1b55dc26b65c`</sub>

### Build the operator-certificate listener list from role declarations

The production two-identity guard in `ansible/playbooks/tasks/tls-identity-preflight.yml` counts every enabled listener that presents the operator certificate. Today `_tls_identity_operator_listeners` is a hard-coded pair (Hysteria on its UDP port and nginx-xhttp on its public TCP port), so another role that serves the operator certificate on the same address is not counted and the guard passes when it should refuse. Each role that serves the operator certificate declares its listener, and the guard builds its list from those declarations.

<sub>was `ANS-1796396521355533` · bug · priority medium · risk standard · history: `openspec/changes/ans-1796396521355533-tls-identity-declared-operator-listeners/` at `1b55dc26b65c`</sub>

### Carry a per-entry allowlist-regime survivability label in the client bundle

Each transport entry of the client bundle carries a label (yes, no, unknown) that says whether its transport class can pass under an allowlist regime. The client stops spending attempts on entries that cannot pass.

Done when:

- The bundle schema carries one optional label per transport entry with values yes, no and unknown; an absent label means unknown.
- The emitter derives the label from a repository-owned table keyed by transport class and never sets yes without a table entry.
- The validator and negative fixtures reject other values.
- The client consumes the label (po4yka/RIPDPI#DAT-1795704964813672); the contract copies stay in sync.

<sub>was `SCR-1795705796387934` · feature · priority medium · risk high · after: Define client field-report v1 and ripdpi-bundle v3 contracts; Generate ripdpi-bundle v3 with endpoint health and field-report config · related: `po4yka/RIPDPI#DAT-1795704964813672`, `po4yka/RIPDPI#DGN-1795704952088416` · history: `openspec/changes/scr-1795705796387934-bundle-allowlist-survivability-label/` at `1b55dc26b65c`</sub>

### Check nested secret keys in the secrets coverage check

`scripts/check-secrets-coverage.py` compares only top-level identifiers (`EXPECTED_SECRET_TOPLEVEL` and the `legitimate` set in `main()`) against `secrets/prod.secrets.example.yaml`. A template that reads a nested key under a secret top-level, such as an `xray` sub-key the example lacks, passes the check and fails only at deploy time. The check resolves attribute and item chains rooted at secret top-levels and reports nested keys that the example document does not define.

<sub>was `SCR-1796397476592460` · bug · priority medium · risk standard · history: `docs/tasks/issues/secrets-coverage-nested-keys.md`, `docs/tasks/work/SCR-1796397476592460.md` at `1b55dc26b65c`</sub>

### Declare Makefile caller-input rules once per goal group

Every Makefile goal that accepts caller data has one declaration of its accepted inputs, goal arity and credential set, and one shared Make macro applies the boundary from it: undeclared command-line variables are refused, declared values reach the target program as literal data, values with `$`, quotes or backticks are refused in every group, each goal's credentials come only from the environment, Make control variables are cleared uniformly, and GNU Make 4.x from `mise.toml` is required. A drift test fails CI when a goal group handles caller input outside the declaration. Today 25 hand-written blocks repeat this pattern with different rules, and four goal families leave a copied original exported, so `$(shell ...)` in their inputs runs on the operator machine. The OpenSpec change compares the designs and records the owner's decisions (Design A; export fix as step 2; per-goal credential sets; uniform character refusal; GNU Make 4.x floor).

Done when:

- `tests/unit/test_make_input_boundary.py` derives the goal-group inventory from the Makefile and fails on a hand-written boundary block, a declaration mismatch, a credential origin check outside the goal's credential set, or a credential name that is also a declared input.
- Hostile spellings (`$(shell touch MARKER)`, `$$(touch MARKER)`, a quote followed by `; touch MARKER`, a backtick) in every declared input never create the marker; migrated goals refuse them before the target program starts.
- The Makefile refuses GNU Make older than 4.x, and `mise.toml` pins the GNU Make 4.x release that operators, hooks and `vpnd` use.
- Every existing Make boundary test in `tests/unit` passes unchanged for valid invocations; `make help` and `docs/reference/make-targets.md` show no unplanned change.
- `make test-unit` and `make docs-check` pass.

<sub>was `SEC-1796032585822084` · chore · priority medium · risk high · history: `openspec/changes/sec-1796032585822084-make-input-boundary/` at `1b55dc26b65c`</sub>

### Deploy a split-hop egress node that publishes no client listener

`make deploy` converges a split-hop egress Node B that publishes no client listener, so the split-hop pilot and the family egress acceptance (`ANS-1794231660855533`) can run. No host that publishes, or may publish, a client listener can skip the SSH promotion sentinel proof.

Done when:

- A `no-public-listener` promotion document is admitted only for a host whose own inventory row records an empty provider listener contract, with no group-wide, override or secrets shadow, and whose effective `vpn` is explicitly egress-only; every other host refuses before SSH.
- The SSH baseline transaction for that kind binds the exact target, keeps fresh status and SFTP on every management transport, and runs no sentinel proof.
- The UpCloud root plans `node_purpose = "split-hop-egress"` with no listener and refuses a public listener for it.
- Unit and Terraform tests cover admission, refusal, the transaction branch and the provider preconditions.

<sub>was `SCR-1794283047368821` · bug · priority medium · risk high · history: `openspec/changes/scr-1794283047368821-split-hop-egress-transportless-deploy/` at `1b55dc26b65c`</sub>

### Fail the block-checker baseline job on wrapper errors

The baseline workflow `.github/workflows/rkn-block-checker-baseline.yml` runs `scripts/run-rkn-block-checker.sh ... || true`, which discards every non-zero exit. A verdict shift (the expected non-zero case) and real failures — a usage error (exit 2), a missing tool or URL set (exit 1), a jq contract failure on malformed tool JSON — all end as a green job; only the artifact upload notices a run that wrote nothing. The wrapper gives a verdict shift its own exit code, and the workflow accepts only that code.

<sub>was `SCR-1796396509542692` · bug · priority medium · risk standard · history: `docs/tasks/issues/block-checker-exit-code-contract.md`, `docs/tasks/work/SCR-1796396509542692.md` at `1b55dc26b65c`</sub>

### Field analytics program: client field reports, per-protocol probes and block detection

The operator can tell a server failure from a network block per client ASN and protocol, using opt-in anonymous client reports.

Done when:

- Children D1 to D7 are done and their `blocked_by` edges stay accurate.
- D2, D3 and D5 are not postponed behind other monitoring work.
- The acceptance evidence is the D7 verification.

<sub>was `EPC-1795085241910080` · epic · priority medium · risk high · related: `po4yka/RIPDPI#DGN-1795085498592630` · history: `openspec/changes/epc-1795085241910080-field-analytics-epic/` at `1b55dc26b65c`</sub>

### Publish one minimum sing-box version for recipients

P0 needs sing-box 1.14.5 or later on the recipient device. Only `docs/reference/client-notes.md` states this limit. The emitter output and the recipient page do not show it, so a recipient with an older client sees a P0 failure without a reason.

Done when:

- One machine-readable minimum client version feeds the emitter output, the recipient page and `docs/reference/client-notes.md`.

<sub>priority high</sub>

### Qualify the next Xray release against DTLS advisories and XHTTP stream regressions

The [2026-12-29 upstream report](https://github.com/XTLS/Xray-core/issues/7814) confirms that v26.12.22 still carries Pion DTLS 3.1.5. Inspection of the embedded Go build information in both checksum-verified Linux amd64 archives (the v26.10.31 repository pin and v26.12.22 staging candidate) confirms the same version. The upstream [peer impersonation advisory](https://github.com/pion/dtls/security/advisories/GHSA-7c2r-jhm9-43vf) is fixed in 3.1.13 and the [session authentication advisory](https://github.com/pion/dtls/security/advisories/GHSA-hhpj-h56m-9f2p) in 3.1.14. This is evidence of an affected dependency, not evidence of a reachable DTLS handshake or compromise in the deployed profiles. The paired RIPDPI libXray v26.11.9 [module manifest](https://github.com/XTLS/libXray/blob/v26.11.9/go.mod) already selects 3.1.15; verify produced AARs separately.

The v26.12.22 XHTTP dialer uses Xray's new internal HTTP/2 implementation rather than the older external Go transport. [Upstream #7821](https://github.com/XTLS/Xray-core/pull/7821), merged 2026-12-30 after that tag, fixes queue stalls and eventual closure of retired busy connections. Its regression tests justify qualifying a subsequent stable tag; they do not establish that the old pinned runtime has this defect or that a filter caused a stall.

Done when:

- Inspect checksum-verified amd64 and arm64 binaries for the current and candidate releases; record embedded module versions and advisory applicability to supported configuration paths. Require a candidate with the two DTLS fixes and check all other current advisories rather than treating a tag or absence of a scanner finding as proof. If a reachable path is found, record a separately reviewed remediation. Do not activate an experimental transport or weaken a trust check.
- Select a GitHub-tagged Latest release that includes the HTTP/2 fixes, or retain the current reviewed pin with the concrete blocker recorded. Do not promote v26.12.22 merely to match Latest or build an unreviewed fork.
- Extend the owned local XHTTP delivery matrix with an independent server stream-limit case and an XMUX retirement case; run the same authenticated workloads against the current and candidate engines, verify bounded completion and closure of connections after active streams finish, and distinguish a local failure from filtered-path evidence. Retain existing wrong-auth, rollback, and useful-payload checks.
- Recheck the paired libXray release and all supported ABI build records when evaluating a client update; do not infer Android exposure from the standalone server archive or change RIPDPI's native Rust transport on that basis.
- Only after the existing release-line admission, native compatibility and 48-hour staging requirements pass, propose the reviewed pin, digests and rollback update. No live rollout, credential access or recipient changes as part of research.

<sub>priority high · risk high</sub>

### Qualify sing-box 1.14.13 for sentinel and recipient profiles

The [stable 1.14.12 release](https://github.com/SagerNet/sing-box/releases/tag/v1.14.12) changes two behaviours used here: [QUIC BBR throughput](https://github.com/SagerNet/sing-box/commit/297a9d4efbfb1bf0a6b935774c92e84540c55ddc) through sing-quic's [bandwidth sampler and pacer fix](https://github.com/SagerNet/sing-quic/commit/bde8d2c8158b6fd9af5aebb359dc46ccb171ba95), and the [URLTest timer](https://github.com/SagerNet/sing-box/commit/f7f915d51b505491544568390dd5e5466f663a74), which skipped alternate scheduled tests. The supported Hysteria2 ECH and BBR recipient pair and the liveness sentinel still pin 1.14.11; the standard artifact uses a 30-minute URLTest interval. The fixes justify qualification, not a claim about measured throughput or a changed filter. The native RIPDPI QUIC and selector engines are separate.

The [stable 1.14.13 release](https://github.com/SagerNet/sing-box/releases/tag/v1.14.13) retains those fixes and includes [Hysteria2 verification and SNI handling](https://github.com/SagerNet/sing-box/commit/36f6b2e7dd613b70b46e26086cbb6ba369c00e88), [UDP sniffing deadlines](https://github.com/SagerNet/sing-box/commit/1608c8d434c7f23ab5586c66a7184c92ef358d02) and [empty UDP datagram handling](https://github.com/SagerNet/sing-box/commit/0aaf842a). The emitted Hysteria2 payload sets a verified server name and does not set disable_sni; the fix is a candidate regression check, not proof that current emitted profiles have a TLS verification defect.

Both official Linux archives were downloaded and their published SHA-256 verified: amd64 `330664c1c5e10594ca2800a92365459afff3edaf1fae23d8231704f9c136bdb6`, arm64 `7575d2f2cbf7b94a69d3d2d14e7c999eb1f26ead5b8fed0679e3170a0fe70b6b`. Both embedded build records still contain Pion DTLS 3.1.5; the [peer impersonation](https://github.com/pion/dtls/security/advisories/GHSA-7c2r-jhm9-43vf) and [session authentication](https://github.com/pion/dtls/security/advisories/GHSA-hhpj-h56m-9f2p) advisories require 3.1.13 and 3.1.14 respectively. Determine applicability to actual supported paths; a linked module is not evidence that a DTLS handshake is reachable. Keep the reviewed 1.14.11 pin until qualification and security review are complete.

Done when:

- Review the upstream stable release and verify the exact amd64 and arm64 archive digests; record provenance and keep the previous binary and profile available for rollback.
- In an isolated test with the same Hysteria 2.14.1 server and fixed workloads, compare 1.14.11, 1.14.12 and 1.14.13 for useful transfer, stalls and completion under bounded delay and loss. Record repeated results for BBR conservative, BBR standard and bandwidth-capped profiles, without claiming a field result.
- Verify P0 authentication, P2 classical and ECH-required profiles, wrong ECH generation refusal, the full payload liveness check, and existing listener, DNS and full-device kill-switch contracts with the candidate engine. Keep the ECH and BBR RIPDPI export refusal unchanged.
- With the existing owned TLS and Hysteria2 control, verify valid identity, incorrect hostname and untrusted chain rejection, classical and ECH-required behavior; exercise empty and nonempty UDP datagrams and bounded idle/sniffing deadlines separately from lost payload. Do not enable disable_sni or relax trust. Verify the candidate dependency advisory reachability before promotion and record any remaining blocker.
- Exercise repeated scheduled URLTest passes against a local test endpoint with an accelerated test interval; show that the candidate does not skip alternate passes. Retain the production 30-minute cadence and the rule that latency-only HEAD results do not prove payload health.
- If the candidate meets the same acceptance gates, align the runtime pins, fixtures, package digests and references in one reviewed change; keep the minimum P0 recipient version a separate contract. If qualification fails, retain 1.14.11 and record the blocker. Do not change a live node or recipient profile as part of qualification.

Tracking: [#1064](https://github.com/po4yka/ripdpi-vpn-deploy/issues/1064).

<sub>priority medium · risk standard</sub>

### Qualify Hysteria 2.14.2 for server restart and transfer recovery

The [stable 2.14.2 release](https://github.com/HyNetworks/hysteria/releases/tag/app/v2.14.2) (2027-01-02 00:23 UTC) includes [server shutdown notification](https://github.com/HyNetworks/hysteria/pull/1760) and [BBR startup after ACK-only traffic](https://github.com/HyNetworks/hysteria/pull/1764). These affect the server restart and BBR resource profiles used here. Upstream also reports less per-packet allocation and fixes for its own client's address changes and share-URI handling. A fix in the standalone client does not establish a fix in the independent RIPDPI or sing-box engines. Neither release notes nor a local test establish filtered-path reachability.

The tag resolves to `a9dfca791f2eaa5ea8e7e15b16ceb84d24769241`. Both upstream Linux binaries were downloaded and their published SHA-256 verified: amd64 `32c9acba1ac1f4b86b1d9b89934a0748064226cab228f06e351db62561f4d359`, arm64 `32b3427eb3b809318d289e311fe19dc30c8864e7427451d4c8add4b10144d2a3`. Both contain Go 1.27.5 and the exact fork `github.com/apernet/quic-go v0.67.1-0.20261229013026-da3c4c8ccae4`, not a standalone upstream quic-go tag. These upstream assets do not substitute for the repository's rebuilt `v2.14.1-go1.27.5` production runtime. Keep the current reviewed pin.

Done when:

- Verify current release and advisory metadata, the exact source commit and published architecture digests. Build the candidate via the existing security-runtime producer with the reviewed compiler and locked modules; record reproducible hashes and embedded build identities for both Linux architectures. Review the full dependency graph and the QUIC fork's applicable advisories. The existing 48-hour publication eligibility check must pass; the release cannot qualify for production before January 4, 2027 00:23 UTC. Missing evidence stays a blocker.
- Compare the pinned 2.14.1 server and candidate under the same owned isolated traffic controls with the fixed supported recipient parsers; the separate sing-box promotion is not a prerequisite. Measure authenticated reconnect time after controlled shutdown and restart, useful payload completion, and repeated recovery, not continuity of an existing connection. Test rollback, unchanged convergence and failed candidate readiness.
- Compare a download followed by an upload, sustained bidirectional transfer and UDP reception for BBR conservative, BBR standard and bandwidth-capped profiles under the same bounded delay and loss. Record delivery, rate, latency, receive drops, CPU, memory and multiple-client fairness against the existing resource bounds. Distinguish server effects from recipient effects and expected loss; do not infer a field bypass.
- Run the exact-version parser, authenticated TCP/UDP/DNS, port-hopping, native activation and Molecule acceptance; verify classical and ECH-required supported profiles, wrong trust and generation rejection, authentication refusal, guarded outbound policy and fallback/rollback. Retain the existing ECH and BBR RIPDPI export refusal and keep client-only Mimic changes out of scope. No change to live hosts, client policy or recipient export is authorized by qualification.
- After the existing [stable-runtime specification](specs/transports/hysteria-stable-runtime.md) gates and separate reviewed acceptance pass, align the runtime producer, source and artifact contracts, role version maps, admitted profiles, test fixtures and references in one reviewed implementation PR; retain the old matching binary and configuration for rollback. If qualification fails, retain 2.14.1 and record the blocker.

<sub>priority medium · risk standard</sub>

### Move more than one datagram per turn in the egress normalizer

The UDP relay loop builds a new selector and moves at most one datagram in each direction for each turn. The 256 KiB receive buffer keeps a burst, but the loop still limits sustained UDP throughput for Hysteria2 and for P0 and P1 UDP.

Done when:

- One association keeps one selector and moves a bounded number of datagrams for each turn, with the destination check for each datagram unchanged.
- A measurement on a Linux staging node records throughput and receive-buffer errors before and after the change.

<sub>priority medium</sub>

### Give the egress normalizer a per-device connection share

The normalizer sees one SOCKS identity for each frontend, not for each device, so its ceilings are shared by every recipient of a node. `REQ-PROTO-RDB-CAPACITY` lets a full pool serve a new request by displacing the least recently active one, but one credential that keeps many streams active, or opens requests fast enough to hold the displacement bound, can still close other recipients' idle streams and cause refusals. Fast association churn can also still hold the UDP port quarantine. A per-device bound needs the device identity at the normalizer or a bound in each frontend.

Done when:

- One device cannot hold more than a stated share of the connection and association ceilings, for both the Xray and the Hysteria2 frontend.
- A test holds that share from one identity and shows that another identity's idle stream survives.
- The spec states the share and what a device over its share observes.

<sub>priority medium</sub>

### Harden server configuration from rollout lessons

Rollouts reproduce from source: the self-steal expiry series follows the installed certificate, observer egress is owned by its firewall renderer, and operator failures name their cause.

Done when:

- The agent unit loads the self-steal certificate only when it is installed, and an unreadable chain reports collection failure for its role.
- The foundation renders the observer ingress and Telegram egress rules from validated inputs.
- The operator records the failing task name, refuses a busy lock and a missing generated inventory with typed categories.
- `AGENTS.md` matches the restored kit read deny.

<sub>was `SEC-1794029167060487` · bug · priority medium · risk high · history: `openspec/changes/sec-1794029167060487-server-config-rollout-lessons/` at `1b55dc26b65c`</sub>

### Keep the Naive and Snell own-address guard in the persisted firewall

Each unit loads its own-address guard (`REQ-PROTO-RDB-DIRECT`) as a separate table when it starts. A Tailnet firewall restore replaces the whole ruleset from its snapshot, so a guard that was loaded after the snapshot is absent until the service restarts, and nothing reports it. The guard also leaves loopback to the application lists, and it matches local addresses only, not IPv6 subnet-router anycast.

Done when:

- The persisted ruleset carries the per-identity rules, so `nftables.service` and the Tailnet snapshots restore them, and a deploy check refuses a running Naive or Snell unit without them.
- A Snell request to `::ffff:127.0.0.1` is refused in a test.
- The guard covers an anycast address of the node when forwarding is on, or a test shows that such an address accepts no connection.

<sub>priority medium</sub>

### Offer X25519MLKEM768 first in the nginx TLS profiles on OpenSSL 3.5

P1 XHTTP, the REALITY self-steal site and the subscription host select the hybrid X25519MLKEM768 group for every client that offers it, on every node whose OpenSSL accepts it. This is the second gap in the ranking of `docs/research/pq-key-agreement-inventory-2026-12.md`: the subscription host delivers per-device credentials over classical TLS today, and the self-steal site decides the P0 group of its node.

Done when:

- On OpenSSL 3.5 and later, the three profiles render `X25519MLKEM768:X25519:prime256v1:secp384r1`; a hybrid client gets X25519MLKEM768 and a classical client gets X25519.
- On older OpenSSL, the three profiles render the classical list and `nginx -t` passes.
- Managed public TLS is qualified on Debian 13 with an exact Certbot pin, and the certificate key type is set to ECDSA P-256 explicitly.
- A Debian 13 staging node shows the selected group for both client kinds.

<sub>was `ANS-1796295992948470` · feature · priority medium · risk high · history: `openspec/changes/ans-1796295992948470-pq-nginx-hybrid-group/` at `1b55dc26b65c`</sub>

### Operate the VPN service without the operator workstation

A Claude cloud session with no secrets, the private ops repository CI and one dedicated egress VPS can deploy the whole VPN service and change any operational setting while the operator MacBook is off. Children W1 to W7 deliver it in dependency order.

Done when:

- W1 to W7 are done and their acceptance evidence is recorded.
- A workstation-off drill receipt shows a cloud-session pull request change a non-secret setting and CI plan, apply, dry-run, deploy, verify and issue one device.
- The MacBook break-glass path works against the same remote state and ops repository.

<sub>was `EPC-1795327697650892` · epic · priority medium · risk high · history: `openspec/changes/epc-1795327697650892-workstation-free-operations-epic/` at `1b55dc26b65c`</sub>

### Pin host keys in the operator node-read scripts

`scripts/probing-summary.sh`, `scripts/sub-reads.sh` and `scripts/field-analytics-block.sh` connect to an existing node with `StrictHostKeyChecking=accept-new` and the operator's ambient SSH configuration, then run `sudo` commands there (the probing aggregator, the subscription read log, a staging nftables table). A connection to a reprovisioned or newly addressed node therefore trusts any host key, so a path attacker can answer it and receive the operator's privileged session. `scripts/issue-bootstrap.sh` already connects to the same nodes with strict checking against the pinned `INSPECT_KNOWN_HOSTS` file. `SEC-1794287701595900` pins first contact during bootstrap and names only `scripts/bootstrap_readiness.py`; these three post-deploy read scripts are outside its scope. They connect only with strict checking against the pinned file and refuse a node without a pin.

<sub>was `SEC-1796398642018725` · bug · priority medium · risk standard · history: `openspec/changes/sec-1796398642018725-operator-read-scripts-pinned-host-keys/` at `1b55dc26b65c`</sub>

### Probe node-initiated connections from the liveness sentinel to separate one-way from two-way blocks

The sentinel path also tests connections that the node starts toward domestic targets. Block detection (D5) can then tell "unreachable for clients only" from "blocked both ways".

Done when:

- A node-side probe reports the result of connections that the node starts toward a configured set of domestic targets, by stage (connect, TLS).
- The result carries a direction label and feeds the D5 rotation hint text.
- Rotation semantics in `fleet-health-rotation` do not change.
- Probe traffic is bounded in rate and target count, and carries no client data.

<sub>was `MON-1795705539639667` · feature · priority medium · risk standard · after: Export continuous per-protocol authenticated probe and aggregate peer metrics · history: `openspec/changes/mon-1795705539639667-node-initiated-direction-probe/` at `1b55dc26b65c`</sub>

### Promote split-hop from pilot to the production family path

A production family cohort can run as a split-hop pair: Node A only accepts client flows and Node B is the only address that recipient sites see. When domestic platforms block the address that sources recipient traffic, the client-facing address and every issued client bundle stay valid. Decision 0003 moves from pilot to an accepted production option, with recorded evidence.

Done when:

- A staging pair passes live acceptance with family egress, fail-closed teardown and a transportless Node B: authenticated client traffic for every enabled family transport leaves from Node B, and stopping the tunnel stops that traffic instead of falling back to Node A.
- A soak of at least 72 hours on the staging pair records that Node A sources no recipient flow, or the operator records an explicit waiver for the flow-data step of the pilot procedure.
- Decision 0003, the tiering table in decision 0002, the pilot guide and the deploy runbook describe split-hop as a production option for family cohorts, with its cost, its failure mode and the hoster-diverse placement rule of decision 0007.
- The production family profile enables the pair with documented toggles; the deploy path refuses a Node A with family egress and no paired Node B.
- The procedure that replaces a blocked Node B egress address (`OPS-1796188499111983`) is a prerequisite and is linked from the runbook.
- Production enablement of each pair stays an operator-authorized live action.

<sub>was `OPS-1796187101182362` · feature · priority medium · risk high · after: Route family transport egress through the split-hop exit node; Deploy a split-hop egress node that publishes no client listener; Make split-hop ingress flows fail fast after the tunnel stops; Add split-hop staging cohort profiles for Node A and Node B; Ship long-lived split-hop research cohorts for a live pair; Close UDP transport, firewall and split-hop gaps from the fleet audit; Rotate a blocked split-hop egress address without client reissue · history: `openspec/changes/ops-1796187101182362-split-hop-production-promotion/` at `1b55dc26b65c`</sub>

### Refuse AmneziaWG signature packets that repeat across nodes or match a public default

Production generates the AmneziaWG signature packets per instance. It refuses a packet that is byte-identical on two nodes or equal to a publicly known upstream default.

Done when:

- Instance creation generates each signature packet from a cryptographic random source within the admitted bounds.
- The production guard refuses an instance set in which a static packet part repeats on two instances or hosts.
- The production guard refuses a packet whose digest matches the pinned list of public default digests.
- The repository stores digests of the public defaults, not the packets.
- Staging keeps the measurement exception that the header guard has.

<sub>was `ANS-1795705936932681` · feature · priority medium · risk standard · after: Deliver AWG range and signature profiles across server and client · related: `po4yka/RIPDPI#UIX-1795704986857984` · history: `openspec/changes/ans-1795705936932681-awg-signature-packet-uniqueness-guard/` at `1b55dc26b65c`</sub>

### Remediate remaining audit and remediation findings

The zone can publish mail and certificate authority policy. Recipients cannot reach benchmarking, NAT64 or 6to4 destinations. Xray runs in the transport sandbox. An expiring self-steal certificate and relay sample drops raise alerts.

Done when:

- The Vultr root plans TXT, CAA and `_dmarc` records and rejects malformed ones.
- The recipient policy, the AWG drop set and the gateway filter refuse `198.18.0.0/15`, `64:ff9b::/96` and `2002::/16`.
- The Xray unit passes the transport sandbox test.
- Promtool tests show the certificate expiry alerts firing for an expiring self-steal certificate, and the relay drop alert firing.
- `scripts/release-inputs.py` emits the relay pin.

<sub>was `SEC-1793790940328939` · bug · priority medium · risk high · history: `openspec/changes/sec-1793790940328939-remaining-audit-remediation/` at `1b55dc26b65c`</sub>

### Renew the REALITY self-steal certificate off-node on a schedule

The P0 self-steal certificate is reissued off-node before it expires, into a new SOPS document ready for a reviewed deploy, without DNS credentials on the node.

Done when:

- No CA contact while more than 30 days remain; no repeated issuance while a renewed document exists.
- A due pair is written only into a new encrypted document; the source is unchanged and no issued key stays on disk.
- A wrong name, key, lifetime, lego version, or a hostname shared with nginx-XHTTP is refused.
- The optional daily operator job is installed only with both documents named.

<sub>was `SCR-1793858662430806` · feature · priority medium · risk standard · history: `openspec/changes/scr-1793858662430806-self-steal-cert-renewal/` at `1b55dc26b65c`</sub>

### Report nginx template validation as unavailable when nginx is missing

`validate_nginx` in `scripts/check-templates-render.py` returns `None` (pass) when `nginx` is not on `PATH`, so every nginx site template passes with no signal on a host without nginx. `validate_xray` reports "unavailable" in the same situation. A broken nginx template can pass locally and the operator never learns that the check did not run. nginx validation reports itself as unavailable, and CI, where nginx is required, fails instead of skipping.

<sub>was `SCR-1796397494511855` · bug · priority medium · risk standard · history: `docs/tasks/issues/nginx-render-check-reports-unavailable.md`, `docs/tasks/work/SCR-1796397494511855.md` at `1b55dc26b65c`</sub>

### Require a preshared key on split-hop WireGuard tunnels

Every split-hop WireGuard tunnel mixes a required preshared key into its handshake, so that recorded inter-node traffic stays confidential after a break of X25519. This is the third gap in the ranking of `docs/research/pq-key-agreement-inventory-2026-12.md`.

Done when:

- Secrets validation refuses a missing, empty or malformed `preshared_key` in `split_hop_ingress_secrets` and `split_hop_egress_secrets`.
- Both tunnel templates always render `PresharedKey`, and no role default is empty.
- A check refuses different split-hop ingress and egress keys.
- A staging tunnel pair passes a handshake and data path with the key before the live pairs change.

<sub>was `ANS-1796296225974174` · feature · priority medium · risk high · history: `openspec/changes/ans-1796296225974174-pq-wireguard-required-psk/` at `1b55dc26b65c`</sub>

### Rotate a blocked split-hop egress address without client reissue

When domestic networks block the address that a split-hop Node B uses for recipient traffic, the operator detects it and moves Node B to a new egress address. Node A, its client-facing address and every issued client bundle stay unchanged.

Done when:

- The node-initiated direction probe runs on Node B, and a failure toward domestic targets is reported as an egress block of that pair, separate from client-direction failures on Node A.
- A documented operator path replaces the Node B egress IPv4, either by a new address generation as in `rotate-service-ip` or by recreating Node B, with no change on Node A and no bundle re-emit.
- The tunnel reconnects after the change because Node A authenticates Node B by key only; recipient traffic stays stopped, not rerouted through Node A, until the tunnel is back.
- Staging evidence: on one pair, a rotation keeps an authenticated client working with its unchanged bundle, and a recipient echo shows the new egress address.
- No address is written to the repository or to a tracked file.

<sub>was `OPS-1796188499111983` · feature · priority medium · risk high · after: Route family transport egress through the split-hop exit node; Deploy a split-hop egress node that publishes no client listener; Probe node-initiated connections from the liveness sentinel to separate one-way from two-way blocks · history: `openspec/changes/ops-1796188499111983-split-hop-egress-rotation/` at `1b55dc26b65c`</sub>

### Route domestic destinations outside the tunnel in emitted client profiles

Profiles that the repository emits for clients send traffic to domestic destinations directly, not through the node. Domestic platforms then see the device's own address in ordinary requests, and the node's egress address stops appearing in their logs. Fewer node addresses burn, and the profile no longer depends on each user configuring split tunneling by hand.

Done when:

- The sing-box payload in `scripts/client_payload.py` routes destinations that match an operator-pinned domestic dataset to `direct`, and resolves their names through a direct resolver, before the `select` fallback.
- The dataset is pinned by version and digest and is supplied by the operator; the repository names no country, carrier or network.
- The rule is on by default for new profiles, and a per-device option turns it off; the existing per-app flags keep their precedence.
- The bundle contract and its reference page state the new payload rules; the paired RIPDPI consumer change is filed in the client repository and linked by qualified ID before release.
- Unit tests render a payload with and without the option and assert the rule order; `scripts/validate-bundle.py` accepts the new payload.
- The reference page states the limit: routing does not hide the VPN from an application that inspects interfaces or binds a socket to the tunnel.

<sub>was `SCR-1796189050566292` · feature · priority medium · risk high · history: `openspec/changes/scr-1796189050566292-client-domestic-direct-routing/` at `1b55dc26b65c`</sub>

### Route operator-supplied Make variables through literal environment capture

The exact-node verbs (`rotate-credentials`, `rollback-xray`, `rollback-config`) now capture `ANSIBLE_LIMIT` as literal data and hand it to their recipes through the environment, but the other operator-supplied Make variables these verbs interpolate into recipe shell text are still expanded as Make and shell syntax: `ROLLBACK_XRAY_VERSION`, `ENV`, `PROVIDER`, `SECRETS_FILE`, `SKIP_PRECHECK` and `ANSIBLE_DIR` in the verb recipes and the prerequisites and audit-log line they run, and `ANSIBLE_LIMIT` itself in `require-inventory` and in the `verify` and `os-maintenance` recipes when those run outside the exact-node verbs. A hostile spelling such as `$(shell ...)`, a command substitution, a quote or a backtick in any of them executes on the operator machine or rewrites the command line. Each must be captured as literal data before recipes expand, validated against its grammar where it has one, and reach recipe shell code only as a quoted environment reference.

Done when:

- For every variable named in the Goal, a hostile spelling (`$(shell touch MARKER)`, `$$(touch MARKER)`, an embedded quote followed by `; touch MARKER`, a backtick substitution) never creates the marker and never appears in the printed recipe (`make -n`) for the affected targets, in the style of `tests/unit/test_operator_verb_scope.py`.
- Values with a grammar (`ENV`, `PROVIDER`, `ROLLBACK_XRAY_VERSION`, `SKIP_PRECHECK`) are refused with a named message when they do not match it, and where a consuming script or play already enforces a grammar, Make uses the same one, with a test that compares the two.
- Valid spellings, including `SECRETS_FILE` and `ANSIBLE_DIR` paths that contain spaces, still reach the real recipes unchanged: a run against recording stand-ins for `ansible-playbook`, `ansible-inventory` and `audit-log.sh` receives the exact values.
- `mise exec -- python3 -m pytest tests/unit/test_operator_verb_scope.py -q` and `make shellcheck` pass.

<sub>was `SCR-1792057680449496` · bug · priority medium · risk standard · history: `docs/tasks/issues/make-variable-literal-capture.md`, `docs/tasks/work/SCR-1792057680449496.md` at `1b55dc26b65c`</sub>

### Scope ansible-lint rule skips to the paths that need them

`.ansible-lint` skips five rules for the whole repository. Their reasons hold only for narrow cases: `name[casing]` and `var-naming[no-role-prefix]` for Molecule verify and test plays, `command-instead-of-module` for read-only `systemctl is-active` assertions in three playbooks. `ignore-errors` is stale because no Ansible task uses `ignore_errors` any more, so the skip only hides future swallowed task errors. `role-name` covers 22 hyphenated roles whose names are public interfaces. Production role code is linted for every rule except where a recorded reason applies.

<sub>was `CIC-1796396443200676` · chore · priority medium · risk standard · history: `docs/tasks/issues/scope-ansible-lint-rule-skips.md`, `docs/tasks/work/CIC-1796396443200676.md` at `1b55dc26b65c`</sub>

### Tolerate only a download failure when seeding the CDN prefix list

The task "Seed CF prefix list (first run)" in `ansible/roles/cdn-front/tasks/enable.yml` treats any non-zero exit as a transient network failure when stderr contains `curl`, `wget` or one of three resolver or connection phrases. The refresh script's own diagnostics, nginx or nft errors that mention a path or URL with `curl`, or any quoted curl output therefore pass, and a genuine misconfiguration converges green with no prefix cache. `refresh-cf-prefixes` reports a download failure with one reserved exit code, and the task tolerates only that code.

<sub>was `ANS-1796397439427323` · bug · priority medium · risk standard · history: `docs/tasks/issues/cdn-front-seed-download-exit-code.md`, `docs/tasks/work/ANS-1796397439427323.md` at `1b55dc26b65c`</sub>

### Verify the block-checker wrapper against the pinned tool output

`scripts/run-rkn-block-checker.sh` normalises the tool's JSON with `.verdicts // .verdict`, a shape that was assumed, not verified, and relies on a manual reminder to re-check it on each version bump. Its default version variable (0.5.0) already lags the hash-locked 0.6.0 pin of the same tool in `requirements.in`. The wrapper also starts one tool process per URL on the unverified guess that a batch mode may not exist, and discards each call's stderr (`2>/dev/null`) behind a synthetic `ERROR` verdict. The wrapper is checked against real output of the pinned release, its version default follows the pin, and a failed probe keeps a categorical reason.

<sub>was `SCR-1796397546637127` · chore · priority medium · risk standard · history: `docs/tasks/issues/block-checker-pinned-cli-fixture.md`, `docs/tasks/work/SCR-1796397546637127.md` at `1b55dc26b65c`</sub>

### Close only test-owned descriptors in the promotion tests

Four cleanup blocks in `tests/unit/test_tailnet_network_promotion.py` (the Executor pipe test, the controller input close test and two `SavedPlan` invalid-descriptor tests) call `os.close` on a descriptor in `finally` and swallow `OSError`, because the code under test may already have closed it. If the number was reused by another open after that first close, the test closes an unrelated descriptor, and the tests never show whether the code under test actually closed it. The tests track ownership and assert the close.

<sub>was `TST-1796397641429731` · chore · priority low · risk standard · history: `docs/tasks/issues/promotion-test-descriptor-ownership.md`, `docs/tasks/work/TST-1796397641429731.md` at `1b55dc26b65c`</sub>

### Drop the non-Linux fsync tolerance from the mirror publisher

`_fsync_path` and `_remove_stage_tree` in `ansible/roles/subscription-host/templates/vpn-sub-mirror.py.j2` swallow `EINVAL` from a directory fsync whenever `sys.platform` is not `linux`, only so that local macOS test fixtures pass. The durability path carries a test-environment branch, and tests on a developer machine do not exercise the real fail-closed fsync behaviour. Every fsync failure raises, and the tests handle the platform at the `os.fsync` boundary instead.

<sub>was `ANS-1796397463543333` · bug · priority low · risk standard · history: `docs/tasks/issues/mirror-publisher-fail-closed-fsync.md`, `docs/tasks/work/ANS-1796397463543333.md` at `1b55dc26b65c`</sub>

### Install build cancellation handlers only on the main thread

`_build_cancellation` in `ansible/roles/runtime-release/files/runtime_build_receipt.py` catches `ValueError` from `signal.signal` and silently drops SIGINT/SIGTERM cancellation, only so that `tests/unit/test_runtime_build_receipt.py` can run converge from a `threading.Thread`. Any other `ValueError` is swallowed too, and a production caller off the main thread silently loses build cancellation. The helper checks the thread explicitly and lets other errors propagate.

<sub>was `ANS-1796397452090510` · bug · priority low · risk standard · history: `docs/tasks/issues/runtime-build-cancellation-main-thread.md`, `docs/tasks/work/ANS-1796397452090510.md` at `1b55dc26b65c`</sub>

### Measure the management route for a host-name transport

`require_management_route` in `scripts/deploy-controller.py` measures the Tailnet route before a dry-run or deploy changes a node, but returns without a probe when the inventory transport is a host name: `ipaddress.ip_address` raises `ValueError` and the gate silently passes. REQ-OPS-ROUTE-SCOPE in `openspec/specs/operations/management-route-warmup/spec.md` currently requires exactly that (host-name transports get no probe), so this change modifies the requirement rather than restoring it. A slow or lossy Tailnet route reached through a MagicDNS or other host name is never measured. The controller resolves a host-name transport and applies the same warm-up and ten-probe gate when it resolves into the Tailnet ranges.

<sub>was `SCR-1796397760296147` · bug · priority low · risk standard · history: `openspec/changes/scr-1796397760296147-management-route-host-name-transport/` at `1b55dc26b65c`</sub>

### Name the netlink message constants in the bootstrap table parser

The netfilter table dump parser in `scripts/tailnet_bootstrap_probe.py` compares message kinds against bare numbers: `3` for `NLMSG_DONE` and `10 << 8` for an `NFT_MSG_NEWTABLE` reply in the nftables subsystem. The dump request in the same function is built from bare numbers too: socket protocol `12`, message type `(10 << 8) | 1` and flags `0x301`. Only inline comments explained the reply kinds, and those comments are gone, so the protocol meaning is invisible and easy to break. The request and the parser use named module constants.

<sub>was `SCR-1796397563019963` · chore · priority low · risk standard · history: `docs/tasks/issues/netlink-message-constants.md`, `docs/tasks/work/SCR-1796397563019963.md` at `1b55dc26b65c`</sub>

### Remove the domutils adapter from the Kuma image

The image replaces `domutils` with `images/observability-kuma/domutils-adapter`, because no published `cheerio` works with the fixed `domutils` 4. The item is done when the lock contains a published `cheerio` that accepts the fixed `parse5` and `domutils`, the adapter and the related overrides are gone, and the runtime compatibility check passes on both architectures.

<sub>chore · priority low · risk standard</sub>

### Remove the ignored subscription bootstrap directory setting

`ansible/roles/subscription-host/defaults/main.yml` keeps `subscription.bootstrap_dir: ""` only for backward compatibility; no task, template, script or `vpnd` code reads it. An inventory that still sets it believes it chooses the bootstrap payload path while the value is ignored. The key leaves the role defaults, and the role refuses a non-empty `subscription.bootstrap_dir` with a message that points at `subscription.subscription_dir`.

<sub>was `ANS-1796397696058626` · chore · priority low · risk standard · history: `openspec/changes/ans-1796397696058626-refuse-subscription-bootstrap-dir/` at `1b55dc26b65c`</sub>

### Remove the nginx validation prefix directory after each template

`validate_nginx` in `scripts/check-templates-render.py` creates a `vpn-nginx-` prefix directory with `tempfile.mkdtemp` for each nginx template, with `logs/` and the nginx temp paths inside it, and its `finally` block removes only the `.conf` file. Every run leaks one directory per template in the temp directory. The prefix directory is removed after each template.

<sub>was `SCR-1796397505153544` · bug · priority low · risk standard · history: `docs/tasks/issues/nginx-render-check-temp-cleanup.md`, `docs/tasks/work/SCR-1796397505153544.md` at `1b55dc26b65c`</sub>

### Remove the unused lookup stub from the canary tests

`_run_canary` in `tests/unit/test_tspu_canary.py` installs a `whois` stub that `scripts/tspu-canary.sh` never calls. The dead setup misleads readers about the script's dependencies. The stub goes.

<sub>was `TST-1796397673583954` · chore · priority low · risk standard · history: `docs/tasks/issues/canary-test-unused-stub.md`, `docs/tasks/work/TST-1796397673583954.md` at `1b55dc26b65c`</sub>

### Rename identifiers that carry forbidden labels and tighten the label check

`LABEL_WORDS` in `tests/unit/test_docs_index.py` matches regulator and filtering-apparatus names only in their exact case, so that existing repository identifiers that contain those tokens still pass: the rule-drift canary (`scripts/tspu-canary.sh`, its Make target, its cron entry in `scripts/install-operator-crons.sh` and `tests/unit/test_tspu_canary.py`) and the block-checker wrapper (`scripts/run-rkn-block-checker.sh`, `scripts/rkn-block-checker-url-set.yaml`, `.github/workflows/rkn-block-checker-baseline.yml`). These names break the hard rule against such labels, and the case-sensitive exception weakens the docs check. The repository names them by technical signature, and the label check matches place, regulator and apparatus names in any case, like the carrier forms.

<sub>was `SCR-1796397953358001` · chore · priority low · risk standard · history: `openspec/changes/scr-1796397953358001-technical-names-for-apparatus-identifiers/` at `1b55dc26b65c`</sub>

### Render the managed-TLS site branch instead of splicing nginx output

For managed TLS, `_port_80_servers(..., acme=True)` in `tests/unit/test_public_site_contract.py` cannot render the site template's alias branch, so it splits the rendered nginx config on `server {`, drops the primary server by string matching and appends `public-acme.conf.j2`. The string surgery can drop or keep the wrong block and does not test what the real templates render together. The test renders the managed-TLS branch directly.

<sub>was `TST-1796397629161783` · chore · priority low · risk standard · history: `docs/tasks/issues/public-site-acme-branch-render.md`, `docs/tasks/work/TST-1796397629161783.md` at `1b55dc26b65c`</sub>

### Replace the dead drift section match with one commit parser

The drift-since-tag step in `.github/workflows/drift.yml` guards its commit parser with `grep -qP '^\[1/3\].*\n.*\(none\)'`. grep matches one line at a time, so that pattern never matches, the negated test is always true, and the branch reduces to "the output contains `[1/3]`". Drift detection also depends on scraping the human-readable section headers of `scripts/drift-since-tag.sh`. The workflow computes the commit list with one parser (or a machine-readable output of the script) and no dead condition.

<sub>was `CIC-1796396483184479` · bug · priority low · risk standard · history: `docs/tasks/issues/drift-workflow-commit-parser.md`, `docs/tasks/work/CIC-1796396483184479.md` at `1b55dc26b65c`</sub>

### Replace unbound-name handlers in the staging cleanup scripts

`_private_parent` in `scripts/vultr-staging-cleanup-guard.py` closes `fd` in its error path and catches `UnboundLocalError` for the case where opening the filesystem anchor failed before `fd` was bound. `scripts/observability-staging-cleanup.py` does the same with `contextlib.suppress(UnboundLocalError, OSError)` around `os.close(descriptor)`. Using a `NameError` subclass as control flow hides real bugs: a renamed variable would be silently swallowed. Both initialise the descriptor before the `try` and close it only when it was opened.

<sub>was `SCR-1796397595121772` · chore · priority low · risk standard · history: `docs/tasks/issues/cleanup-guard-descriptor-init.md`, `docs/tasks/work/SCR-1796397595121772.md` at `1b55dc26b65c`</sub>

### Report a retained private root after failed staging preparation

When `prepare()` in `scripts/prepare-observability-staging.py` fails, its cleanup of the partially created private root (`_remove_contents` and the `rmdir` of the bound root) swallows every `OSError` with a bare `pass`. The original error is re-raised, but the operator gets no signal that a partially populated private staging root, which can hold secret-bearing material, stayed on disk, and a retry then meets an existing root. A failed cleanup is reported with the original error.

<sub>was `SCR-1796397528702836` · bug · priority low · risk standard · history: `docs/tasks/issues/observability-staging-cleanup-notice.md`, `docs/tasks/work/SCR-1796397528702836.md` at `1b55dc26b65c`</sub>

### Report engine and log cleanup failures in protocol liveness

`scripts/vpn-protocol-liveness.py` swallows two kinds of cleanup failure. `stop_process` ignores `OSError` and `TimeoutExpired` from `terminate()`/`kill()` and `wait()`, so a sing-box, Xray or AWG engine that survives SIGKILL stays running; the `finally` path of `probe_runtime_profiles` does not re-check it, and a leaked engine and its listeners can collide with the next probe run. The same `finally` swallows any `OSError` from unlinking the per-run engine log, so logs that can hold endpoint details accumulate on a root-run sentinel with no signal. Both failures become visible in the report.

<sub>was `MON-1796397578622220` · bug · priority low · risk standard · history: `docs/tasks/issues/liveness-cleanup-failures.md`, `docs/tasks/work/MON-1796397578622220.md` at `1b55dc26b65c`</sub>

### Stop reporting an unverifiable UDP probe in the node healthcheck

The UDP/443 block of `scripts/healthcheck.sh` runs `nc -u -w 1 -z` and greps for `succeeded`. UDP has no handshake, so the result says nothing about Hysteria reachability; on failure it prints "unverified" and never fails the healthcheck, and on "success" it prints `OK` for a probe that proved nothing. The healthcheck either checks Hysteria with a real handshake or stops reporting a UDP result and points to the authenticated liveness probe.

<sub>was `SCR-1796397516049530` · bug · priority low · risk standard · history: `docs/tasks/issues/healthcheck-udp-probe.md`, `docs/tasks/work/SCR-1796397516049530.md` at `1b55dc26b65c`</sub>

### Surface unexpected errors in the failover test fixtures

The relay and SOCKS fixtures in `tests/unit/test_transport_destination_failover.py` swallow every `OSError` (and, in the SOCKS handler, every `ValueError`) because cancellation and reset tests close sockets under them. Unexpected fixture faults — bind or permission errors, protocol bugs, request parsing errors — are hidden as well, so a failover test can pass or hang for the wrong reason. The fixtures tolerate only the expected disconnect errors and surface anything else.

<sub>was `TST-1796397657998406` · chore · priority low · risk standard · history: `docs/tasks/issues/failover-fixture-expected-errors.md`, `docs/tasks/work/TST-1796397657998406.md` at `1b55dc26b65c`</sub>

### Retire the unused AWG evidence secrets block

[Decision 0036](decisions/0036-remove-real-vps-awg-nat-lane.md) removed the only consumer of `real_vps_awg_nat_secrets`. The block stays in the secrets schema and the example, because an operator document can still contain it.

Done when:

- No operator secrets document contains `real_vps_awg_nat_secrets`.
- The schema, the example, `scripts/check-secrets-coverage.py`, `docs/reference/secrets.md` and `tests/unit/test_secrets_schema.py` no longer name the block.

### Check revoked identities in the credential rotation playbook

`ansible/playbooks/site.yml` runs `tasks/revoked-identity-preflight.yml` before its first role. `ansible/playbooks/rotate-credentials.yml` also applies the Xray and Hysteria roles, but it does not run this check. An old secrets document that is used only for a rotation is therefore not compared with the identities that the node recorded as revoked.

Done when:

- `rotate-credentials.yml` runs the same check before its first role, and a test proves the refusal and the order.
- A lifecycle `revoke`, `replace` or `rotate` records the retired identities of the selected device, and of no other device, so that a later `site.yml` deploy of the older document refuses.
- `make naive-revoke` and `make awg-revoke` mark the removed identity, so that the same check refuses an older document that holds it.

## Research

Questions to answer before any change is planned.

### Assess AmneziaWG wire-version and arm64 compatibility

Record which exact AmneziaWG server/client versions can use the current parameter and delivery contracts. Separate supported behavior from newer upstream fields and unresolved Android arm64 S3/S4 behavior.

Done when:

- A record in `docs/research/` contains an exact source/build/ABI matrix and a field-by-field comparison of server, emitter and consumer support.
- Native parser and bidirectional TCP/UDP/DNS observations identify each tested tuple; missing cases remain explicitly unverified.
- Any proposed nonzero S3/S4 safe floor has all physical arm64 evidence required by the existing contract, including three reconnects, sustained transfer and captured H4 bytes. Issue closure alone is insufficient.
- The record classifies each tuple as supported, rejected or unverified and identifies any required follow-up backlog item before adoption.

<sub>was `TST-1792263206120096` · research · priority medium · risk standard · history: `docs/tasks/issues/awg-wire-version-compatibility.md`, `docs/tasks/work/TST-1792263206120096.md` at `1b55dc26b65c`</sub>

### Assess exact Realm peer interoperability

Determine which exact peers can use the pinned Realm service, separating authenticated rendezvous from the direct QUIC data path.

Done when:

- A record in `docs/research/` identifies exact tags, commits and binaries for each service/peer tuple; it makes no open-ended minimum-version claim.
- An isolated matrix includes the pinned sing-box control and candidate native/mixed peers, with TLS identity, valid/invalid auth and mismatched protocol outcomes recorded separately.
- Each positive tuple has authenticated rendezvous and direct bidirectional TCP/UDP observations. A UDP-blocked or failed hole-punch case cannot pass from a successful rendezvous response alone.
- The record lists tested NAT conditions and unverified cases, and gives a supported/rejected/unverified decision for each tuple. Any proposed pin or peer-contract change is assigned to a separate backlog item.

<sub>was `TST-1792263213110841` · research · priority medium · risk standard · history: `docs/tasks/issues/realm-peer-interoperability.md`, `docs/tasks/work/TST-1792263213110841.md` at `1b55dc26b65c`</sub>

### Evaluate owned-endpoint HTTP tunnel integration

Implement and review a credential-free paired TrustTunnel qualification harness before any owned-endpoint integration decision.

<sub>was `TST-1795530459812389` · research · priority medium · risk high · history: `openspec/changes/tst-1795530459812389-evaluate-owned-endpoint-http-tunnel-integration/` at `1b55dc26b65c`</sub>

### Measure client key shares and node TLS library versions for the post-quantum inventory

The inventory page states, from observation, the key shares of the supported clients for P0 and P2, the nginx and OpenSSL versions on each current node, the Go version of the Naive build, the WARP tunnel key agreement and the Hysteria ECH key type.

Done when:

- The P0 and P2 key shares of the pinned sing-box client and of the RIPDPI client are captured and recorded.
- The nginx and OpenSSL package versions of every current node are recorded, read through the managed read-only path.
- The Go version of the Naive build, the WARP tunnel key agreement and the Hysteria ECH key type are recorded, each with its source.
- Each new gap has its own portfolio task, or a reason in the record why it needs none.
- The record holds no address, key, share link or other secret value.

<sub>was `SEC-1796296656683615` · research · priority medium · risk standard · history: `docs/tasks/issues/pq-key-share-measurements.md`, `docs/tasks/work/SEC-1796296656683615.md` at `1b55dc26b65c`</sub>

### Measure whether an owned REALITY target extends node address lifetime

A measured answer to whether P0 nodes should use the owned self-steal REALITY target by default. A public guide from September 2026 names a certificate of large unrelated sites on a small hosting address as a scanner signal, which is what a borrowed REALITY target presents. Public reports from the same period also describe blocks of self-steal nodes. Neither claim is measured, so the default must come from the operator's own comparison.

Done when:

- A method fixes node pairs per hoster family, an equal client load, and the evidence: filtered-side address attestations and exposure audit findings over at least four weeks.
- A report under `docs/measurements/` gives address lifetime and reachability per arm, the sample size and the limits; fewer than two pairs per arm is recorded as inconclusive.
- The `reality-self-steal` row of decision 0002 records the outcome, and a follow-up task promotes the owned target or records why the default stays borrowed.
- The renewal prerequisite (`SCR-1793858662430806`) is named in the follow-up if promotion is chosen.

<sub>was `SEC-1796189857666793` · research · priority medium · risk standard · after: Audit node public exposure as an internet-wide scanner records it · history: `docs/tasks/issues/reality-owned-target-lifetime.md`, `docs/tasks/work/SEC-1796189857666793.md` at `1b55dc26b65c`</sub>

### Qualify session-mediated relay fallback before admission

Implement and review a bounded local qualification harness before deciding whether to integrate this experimental fallback.

<sub>was `TST-1795530650798260` · research · priority medium · risk high · history: `openspec/changes/tst-1795530650798260-qualify-session-mediated-relay-fallback-before-admission/` at `1b55dc26b65c`</sub>

### Qualify storage-mediated fallback before admission

Implement and review a bounded local qualification harness before deciding whether to integrate this experimental fallback.

<sub>was `XRY-1795014272195404` · research · priority medium · risk high · history: `openspec/changes/xry-1795014272195404-qualify-storage-mediated-fallback-before-admission/` at `1b55dc26b65c`</sub>

### Verify P0 multiplexing wire compatibility

Determine whether emitted P0 sing-box smux profiles interoperate with the pinned Xray VLESS/REALITY server. Separate smux, Mux.Cool, XUDP and XHTTP XMUX instead of treating their names as equivalent.

Done when:

- A record in `docs/research/` maps exact server/client builds and dependencies to the emitted mux shape, with a source-level wire comparison.
- An isolated native matrix uses the unchanged emitted mux profile and a Vision control; it records authenticated concurrent TCP streams, UDP/DNS traffic, reconnects and primary/fallback listeners when emitted.
- Wrong credentials, unsupported framing and interrupted sessions have explicit outcomes; no case silently uses a direct or different transport path to turn a failure into success.
- Each tuple is supported, rejected or unverified with native evidence. Any confirmed incompatibility gets a separate backlog item before server/client contracts or delivery claims change.

<sub>was `TST-1792263213777327` · research · priority medium · risk standard · history: `docs/tasks/issues/p0-multiplexing-compatibility.md`, `docs/tasks/work/TST-1792263213777327.md` at `1b55dc26b65c`</sub>

### Triage tier-2 and tier-3 findings from 2026-08-23 plumbing audit

Remaining findings from the 2026-08-23 deep audit of scripts/tests/tasking are triaged into planned work or explicit rejections, so no audit finding is lost. Tier-2 candidates: decrypt-secrets.sh zero coverage; blue-green/fleet-rotate happy-path tests; shellcheck gate for root-side .j2 templates; UTF-8 encoding sweep (~40 sites); local validate without terraform init; exception-root local validation; galaxy collections local install; tool-pinning consistency; check-prereqs expansion; ci-fast parallelization. Full list: the rejected and deferred section of `plans/README.md` at `1b55dc26b65c`.

Done when:

- Every tier-2 finding has either a backlog item or a recorded rejection reason.
- Tier-3 polish items are either folded into tier-2 items or explicitly rejected with rationale.
- The decision summary is recorded before any implementation starts.

<sub>was `OPS-1787495860232652` · research · priority low · risk standard · history: `docs/tasks/issues/audit-backlog-tier2-tier3-triage.md`, `docs/tasks/work/OPS-1787495860232652.md` at `1b55dc26b65c`</sub>

# Resource-bounded observability on existing hosts

> **Status:** Current · **Type:** reference · **Tier:** — · **Reviewed:** 2026-11-05

The active topology is schema 2: one to ten VPN nodes, exactly one also with `collector` capability, and a typed `uptime-kuma` observer on an independent existing host. The observer is outside the VPN fleet inventory. Its server and backup volume are separately owned by Terraform. Component lifecycle commands do not create servers, volumes, paid monitoring accounts, DNS or public monitoring listeners.

The tracked `observability_contract.enabled_environments` admits `staging` and the approved rebuild workspaces `p0-upcloud`, `p1-scaleway`, `p2-vultr` and `observer-upcloud`. Other environments, including the generic `prod` name, stay disabled. Inventory derives scope from `HOSTS` and rejects mixed enabled/disabled environments before provider access. Strict secret checks require explicit `--environment` values. The operator keeps each exact workspace name and checks its inventory and topology binding; notification drills remain staging-only. Retire installed components before removing their workspace from this allowlist.

This runbook does not authorize host access, deployment, new credentials, service interruptions or cutover. Preserve any working old alarm route until the replacement has positive acceptance. The old dedicated topology and `OBSERVABILITY_HOST_CLASSES` / `OBSERVABILITY_SENTINELS_JSON` are rejected. The `deadman` operator component and dedicated host bootstrap are retired. Old task receipts and retained encrypted credentials do not accept this design.

The source acceptance completed under `MON-1792080593038468` in October. It did not accept an external deployment. A later, separately authorized service rollout installed vmagent 1.155.0, the collector and the independent observer. Refreshed panel-only and recovery checks passed on 2026-11-04; see the [deployment snapshot](deployment-status.md). Telegram delivery and human notification receipts were outside that selected mode. Do not reopen the cancelled historical acceptance task to operate this service.

The previous Prometheus Agent 3.14.0 failed to deliver unsent pre-restart samples in an outage drill. The accepted sender is vmagent 1.155.0 with a byte-bounded persistent queue. Retained files and replay logs alone do not prove delivery. Future sender changes still require historical sample checks after clean and abrupt restarts and the selected resource and live gates.

## Current contract and task history

The approved fresh-service rebuild is the backlog item [Rebuild cloud VPN service with automatic HTTPS renewal](../backlog.md#rebuild-cloud-vpn-service-with-automatic-https-renewal) (was `OPS-1792927264049641`). Its panel-only mode uses N node monitors plus one pipeline monitor, without Telegram credentials, delivery producers or notification-receipt claims. Transition to this mode retires the exact delivery units and alerting credentials; co-hosted node heartbeats and collector data remain. Host provisioning and paid storage belong to the separate approved Terraform/bootstrap plan. This does not remove the environment, resource, runtime or live acceptance gates below.

When an older monitoring task or proposal leads here, use the [resource-bounded observability spec](../specs/operations/resource-bounded-observability.md) for the replacement contract. The machine-readable topology is [schema 2](../../contract/observability-topology.schema.json); the tracked environment allowlist is in [all.yml](../../ansible/group_vars/all.yml). This runbook describes the current operator workflow.

Historical task records and archived proposals were removed from the tree and stay in git history at `1b55dc26b65c` (`docs/tasks/issues/` and `openspec/changes/archive/`):

| Former task | Relationship to the current contract | Evidence and next step |
|---|---|---|
| `TST-1787850553468536` — fleet observation | Passive inspection and authenticated external client probes are separate evidence producers, consumed by monitoring. | Keep client-path provenance, freshness and quorum separate from host health; see [evidence boundaries](#metric-and-alert-contracts). Its verification records cancellation (`dropped`), not passed acceptance. |
| `MON-1788008977760206` — centralized observability | Historical collection and alerting foundation; its dedicated control-plane/dead-man topology is superseded. | Its verification records cancellation (`dropped`), not passed acceptance. Prior source/CI results do not establish replacement host admission or live acceptance. |
| `MON-1790650904289505` — dedicated staging acceptance | Cancelled historical work whose three-host deployment intent is replaced. Retained resources still use [guarded cleanup](#retained-dedicated-staging-cleanup-only). | Owner cancellation is not passed acceptance; do not resume retired deployment commands or transfer receipts to the replacement topology. |
| `MON-1790835036464962` — original external acceptance | External completion scope cancelled by the owner on 2026-10-15. | Historical local observations do not accept live deployment or human delivery. |
| `MON-1792080593038468` — isolated source acceptance | Source successor: private collector, bounded sender and independent observer capability. | Exact-source gates and real isolated runtime acceptance passed; future host admission, VPN non-regression and human receipt remain outside this task. |

## Data paths

The diagram shows the three monitoring paths. It agrees with the service diagram in the [README](../../README.md). All paths stay inside the Tailnet.

```mermaid
flowchart LR
    Node["VPN node agent<br/>vmagent sender"]
    Ingress["Collector ingress<br/>nginx, TCP/9443"]
    Relay["vmagent relay<br/>127.0.0.1:19091"]
    Prom[("Prometheus<br/>127.0.0.1:9090")]
    Kuma["Independent observer<br/>Uptime Kuma, TCP/9444"]
    Node -->|"remote write, client certificate"| Ingress
    Ingress -->|"write with private ingress label"| Relay
    Relay -->|"remote write"| Prom
    Node -->|"heartbeat push every 60 s"| Kuma
    Prom -->|"pipeline push from the collector"| Kuma
```

The collector never sends a heartbeat for another node. Each node pushes its own heartbeat directly to the observer.

## Inputs and exact-host authority

For an authorized fleet inventory refresh supply one capability and failure domain per existing node, plus the independent observer's technical identity:

```sh
export OBSERVABILITY_CAPABILITIES="vpn+collector,vpn,vpn"
export OBSERVABILITY_FAILURE_DOMAINS="node-a,node-b,node-c"
export OBSERVABILITY_OBSERVER_ALIAS="observer-a"
export OBSERVABILITY_OBSERVER_DOMAIN="observer-a"
```

Every fleet host remains in `vpn`; the collector additionally has membership in `vpn-observability-control`, without redefining its SSH identity. The observer uses a separately maintained exact-host inventory section `[observability-kuma]`, `observability_observer_kind=uptime-kuma`, an explicit environment, and the same topology binding. Do not import VPN baseline or firewall roles onto the observer. Its guest ruleset is the Tailnet bootstrap foundation from `scripts/tailnet_firewall.py`; set the host variable `observability_kuma_guest_firewall` in the `[observability-kuma]` section so the foundation also renders the private push ingress on TCP/9444 and, in `telegram` mode, the Kuma container egress to the provider resolvers and the Telegram API network. Without it the foundation drops both. The foundation keeps an existing owned `/etc/nftables.conf`, so the input takes effect when the observer is recreated or its foundation is reapplied. Observer alias and failure domain must not equal any fleet identity; actual host/network independence still needs admission.

Select `agent`, `control-plane`, or `kuma`:

```sh
export OBSERVABILITY_INVENTORY="/owner/private/path/inventory.ini"
export OBSERVABILITY_HOST="node-a"
export OBSERVABILITY_ENVIRONMENT="staging"
export OBSERVABILITY_COMPONENT="control-plane"
export OBSERVABILITY_KNOWN_HOSTS="/owner/private/path/known_hosts"
export OBSERVABILITY_SECRETS_FILE="/owner/private/path/runtime.secrets.yml"
export OBSERVABILITY_VARS="/owner/private/path/component-vars.yml"
```

Private vars and materialized SOPS inputs must be same-owner, mode-0600 regular files below owner-controlled non-symlink paths. The vars file contains the complete selected role mapping with `enabled: true`, plus its producer configuration. Defaults describe the current contract; they are deliberately inert, not a ready deployment. Pin the real vmagent, Prometheus and Alertmanager archives and digests independently. The collector relay has its own `observability_control_plane.relay` pin (`version`, `urls`, `sha256`, `archive_members` with `vmagent-prod`) and install root `/opt/observability-collector-vmagent`; it does not share the sender's pin. Use distinct sender certificates and one Kuma token per monitor. For each architecture, keep the selected version, URL, checksum, `archive_members` and `promtool_archive_members` on the same release. A copied member path from an older release can fail extraction even when the new archive checksum is correct. Review all these fields before rotation.

Set `observability_kuma_secrets.notification_mode` explicitly. `panel-only` uses N node monitor bindings plus one pipeline binding and the existing backup recipient. It has no delivery monitor or Telegram credential. The optional `telegram` mode uses N+2 bindings and a distinct secondary Telegram credential. The collector alerting selection and push producer kinds must agree with this mode; missing credentials do not select panel-only mode implicitly.

Before collector installation, converge `firewall_tailnet_collector_ingress` through the ordinary full-site dry-run and deployment. Its private override contains `address` (the observed collector Tailnet IPv4) and `sources` (one to ten unique exact Tailnet IPv4 senders). The rule admits only TCP/9443 on `tailscale0`; SSH and public TCP port ownership conflicts refuse before mutation. Component lifecycle commands do not change the canonical guest firewall.

The controller binds capabilities, provider/environment and source revision to the canonical topology. It isolates one literal host and disables ambient Ansible discovery, SSH configuration/proxies/multiplexing, debug and diff. It never runs `site.yml` or prints secret values or rendered secret content.

A failed Ansible run prints `ansible command failed` followed by at most four `; failed-task=<role : task> host=<alias>` fields. The controller reads Ansible stdout only to find the `TASK [...]` or `RUNNING HANDLER [...]` header before each `fatal:`/`failed:` line. It discards all task output, module arguments and messages, and does not store the stream. A task name longer than 120 characters or outside `A-Z a-z 0-9 space _ . : / + -` (for example a templated name) is reported as `unnamed-task`.

## Command effects

Full VPN deployment preserves independently managed monitoring components. Use the exact-host component commands below to install, rotate or remove an agent. Do not pass role mappings through ordinary deployment overrides.

| Command | Effect and authority |
|---|---|
| `make observability-render` | In-memory local template render; no SSH or host facts, no rendered secrets on stdout. Host admission remains unverified. |
| `make observability-validate` | Ansible syntax validation; no host contact. |
| `make observability-check` | Explicit authorized host access using Ansible check mode; not runtime acceptance. |
| `make observability-status` | Read-only exact-host service/readiness inspection; not client or notification proof. |
| `make observability-deploy` | Initial selected-role installation; refuses an existing primary unit. |
| `make observability-rotate` | Authorized selected-role convergence with replacement private inputs. |
| `make observability-rollback` | Collector only: exact retained generation and digest-bound previous vars/secrets. |
| `make observability-remove` | Disable only the selected monitoring component using its private deployment snapshot; retain data and secrets. |
| `make observability-drill` | Explicit staging notification injection; requires human observation separately. |
| `make observability-silence-create` / `delete` | Finite scoped suppression through the authenticated gateway. |
| `make observability-pki-prepare` | Explicit local generation of new private IP-SAN PKI, encrypted to the approved age recipient. No host or notification access. |

Collector status reports include `notification_mode` from the installed Prometheus unit. Panel-only status checks collection and pipeline units without notification credentials. A missing or invalid installed mode reports `unknown` and `degraded`; it never infers a healthy panel-only mode from a missing credential. The opt-in protocol-liveness adapter timer reports `not-installed` when systemd has no unit file for it, and that state does not degrade the collector; an installed adapter timer must be active.

The CLI check verb additionally requires `--confirm-host-access`; Make supplies it only for the explicitly selected check target. Other lifecycle confirmations remain mandatory.

## Private PKI preparation

Create a private JSON configuration with exactly `schema_version: 1`, `collector_address`, `observer_address`, `node_ids` and `recipient`. Addresses must be distinct literal RFC1918/CGNAT IPv4 addresses, node IDs must be the exact one-to-ten topology identities, and the recipient must be the approved existing age public recipient. Configuration and output parent must be private; output must not exist.

```sh
make observability-pki-prepare \
  OBSERVABILITY_PKI_CONFIG="/owner/private/path/pki-config.json" \
  OBSERVABILITY_PKI_OUTPUT="/owner/private/path/pki.sops.yaml"
```

The encrypted bundle separates `runtime` fields from `authorities`. Merge only runtime fields into the existing SOPS document; it is a PKI fragment, not complete runtime credentials. Keep authority keys and CA database state encrypted on the controller, never deploy them. The collector certificate uses the collector IP SAN, Kuma uses its own IP SAN and separate CA, and each node receives a distinct clientAuth identity. Certificates expire within 90 days; plan an approved rotation before expiry. Verify new certificates and the updated CRL before activation; never disable verification or reuse keys.

## Admission and resource boundaries

The collector's Prometheus, Alertmanager, relay, adapters, gateway and private ingress share `observability-collector.slice`: MemoryMax 512 MiB, CPUQuota 20% of one CPU, low IO weight. Ingress uses an isolated master of the already installed nginx binary in that slice. Its config, PID, credentials and private 9443 listener are separate from the public VPN nginx; unrelated sites and 80/443 listeners are not edited.

Ingress does not proxy to Prometheus directly. It forwards the authenticated write to a loopback vmagent relay on `127.0.0.1:19091` as `/api/v1/write?extra_label=<ingress label>=<id>`, where `<id>` is the certificate-bound path identity. vmagent appends extra labels after the payload labels rather than replacing them, and a payload may repeat any label name, so a public name such as `ingress_node` could be read from a forged payload copy. The ingress label name is therefore `ingress_` and 32 hex characters of a SHA-256 over the collector's private TLS server key, rendered into both the ingress route and the relay rules; no sender holds that key, so no payload can carry the label. The relay drops any payload `node` and `ingress_node` label and maps the ingress label to `node`, so one sender cannot write series for another node. Families that describe something other than their sender are accepted only from their owner: `vpn_protocol_probe_*` only from the collector's own cohosted agent (`observability_push.node_id`), the only holder of the published liveness evidence, whose probe series keep the payload `node` as the probed node; `vpn_field_report_*` only from the subscription hosts listed in `observability_control_plane.field_report.source_nodes` (each must be an enrolled identity), and the field-report rules read only those nodes. `vpn_awg_*` and `vpn_hysteria_*` describe their sender and are accepted from every node under its certificate identity. The relay then applies the sender's metric and label allowlist again (`observability-prometheus-relay-relabel.yml.j2`), so a node cannot store a series that its own sender would have dropped, and it accepts only the sender's three job names, so a node cannot write under a collector-local job; the two lists are literals and a unit test fails when they differ. The relay also refuses series with more than 16 labels, a label name over 64 bytes or a label value over 128 bytes, and it accepts at most 2,200 unique series for each hour for each enrolled node (`relay_series_per_node`). That series limit covers the whole relay, not each certificate: a node that fills it stops new series from other nodes for the rest of the hour, while series that are already known continue. Rejected series are dropped without an error to the sender and are counted in the relay's `vmagent_hourly_series_limit_rows_dropped_total` and `vm_rows_ignored_total`. It then writes to Prometheus on `127.0.0.1:9090` with the Prometheus wire protocol. The relay has no on-disk queue during operation: it returns HTTP 429 while Prometheus is unavailable, and the sender's durable queue keeps the data. On graceful stop it can flush in-memory blocks to a 64 MiB queue at `/var/lib/observability-prometheus/relay-queue`, which the disk guard counts. It has MemoryMax 128 MiB and `-memory.allowedBytes` 32 MiB inside the collector slice. Prometheus rejections after relay acceptance (for example samples outside the retention window) are dropped at the relay and are not visible in sender discard counters. The collector Prometheus scrapes only the relay's remote-write drop, error and retry counters from its loopback `/metrics`; `ObservabilityCollectorRelayDeliveryLoss` fires when relay drops increase. Loss from an abrupt relay stop leaves no counter.

The local agent and heartbeat jobs share `observability-agent.slice`: 192 MiB and 10% of one CPU. The collector host therefore budgets 704 MiB and 30% in total. Agents use 60-second scrapes, at most 2,000 samples across local jobs, one vmagent remote-write worker and no fresh-data bypass workers. The persistent queue setting is 512 MiB; the pinned upstream minimum rounds it to 512 MiB plus 128 bytes. This limits pending data by size, not age or total allocated blocks. Admission reserves 2 GiB for segment overhead plus the filesystem reserve. Queue saturation discards oldest unsent blocks and must be reported as delivery loss. VPN units stay outside both slices. One sender worker does not guarantee replay order: an interrupted worker batch can return behind newer queued blocks. The collector accepts reordered samples within its configured seven-day window relative to the global TSDB maximum timestamp. The queue has no age limit; this window is not a wall-clock durability guarantee. Samples rejected outside the window are HTTP delivery loss. Exact in-window history and measured late-history replay resource admission are required before rollout; small receiver tests do not prove seven-day capacity. Certificate expiry alerts cover the observability client certificate (`role="observability-sender"`) and, when the agent finds the installed self-steal chain, the REALITY self-steal leaf (`role="reality-self-steal"`). An optional daily operator job can issue a new pair, but only a reviewed deployment installs it on the node; see [REALITY self-steal renewal](../how-to/certificates.md#reality-self-steal-renewal). An unreadable chain raises `ObservabilityCertificateCollectionFailed` for `role="reality-self-steal"`. `ObservabilityAgentDeliveryLoss` reports queue/HTTP discards and native label-limit rejections after their counters reach the collector. It means incomplete telemetry, not a VPN failure; a disconnected collector cannot report the event immediately.

Candidate activation gracefully stops the old sender and retains a root-private copy of its complete native queue under the same publisher lock as binary, credential and primary-unit publication. Rejected or interrupted candidates restore queue bytes and read bookkeeping in place before the previous sender starts. The copy remains until the accepted receipt is durable; partial cleanup is recovered on the next convergence. Unfinished publication blocks unattended start without a live publisher. Working queue and retained copy each fit 1 GiB within the existing 2 GiB admission and filesystem reserve; unknown native layout, foreign ownership, nested mounts or insufficient capacity refuse before publication. The accepted vmagent v1.155.0 profile and the v1.159.0 candidate use one worker and a zero-memory queue. Test the candidate with the isolated queue drill before deployment. Keep the previous binary and queue for rollback. Source/native acceptance requires actual delivery of the exact historical nonce after a rejected activation; source checks do not establish live fleet or host power-loss acceptance.

The queue is bound to its single receiver before activation. A changed receiver or populated unbound queue refuses before mutation; do not delete it or the retired Prometheus WAL automatically. Retained WAL is not replayable by vmagent. Resolve a receiver migration with explicit offline data-handling authority. vmagent uses `/opt/observability-vmagent`; the retired Prometheus release root is retained separately so its public binary link remains usable for rollback. Status uses vmagent's loopback `/ready`; readiness is not backlog delivery. Activation and recovery additionally require the managed process to own the loopback listener, with unchanged process identity before and after HTTP readiness. A successful response from another process cannot accept a cutover.

Before mutation require the configured private address locally, at least 1 GiB MemAvailable, and free filesystem space for 2 GiB monitoring data plus max(5 GiB, 20% filesystem size) reserve and measured burst/stop headroom. Blocks retain at most seven days/1 GiB; this is not a total filesystem quota. The total data high-water mark is 2 GiB. The five-second reserve guard latches receiver/ingress off on pressure; its watchdog also bounds a hung guard. Headroom must exceed twice measured peak write rate times the watchdog plus measured shutdown bound. On a shared filesystem, admission counts both the collector's 2 GiB and the sender's 2 GiB allowances; the reserve guard also protects the sender's remaining allowance. A synthetic value is not a measured admission result. After pressure, inspect the filesystem and perform explicit recovery; restarting a receiver must not bypass the latch.

Admit Kuma only on the approved independent host with existing Docker, nginx, age, private connectivity and separate backup storage. It needs 768 MiB MemAvailable, 3 GiB data allowance plus the same host reserve. Its pinned rootless container is capped at 512 MiB and 0.25 CPU; no Docker socket, privileged mode, public port or new runtime installation is allowed.

Failed resource or load tests stop deployment. Do not automatically increase limits, resize hosts, install missing infrastructure, or purchase capacity.

## Metric and alert contracts

The authoritative family allowlist is `contract/observability-metric-manifest.example.json`; the expected-node/profile set is `contract/observability-expected-inventory.example.json`. Treat those as versioned contracts, not examples to extend ad hoc on a host. A new family, label, state, or cardinality bound requires a reviewed source change and its schema/redaction tests. Never forward journals, request destinations, peer addresses, SNI values, client identity, user traffic, or credential-derived values as metrics or annotations.

| Contract group | Owned evidence | Truth boundary |
|---|---|---|
| `vpn_observability_adapter_*` and `vpn_observability_node_manifest_identity` | adapter completion and deployed source identity | local collection and identity comparison only |
| `vpn_watchdog_*` | watchdog run, freshness, result, restart/rate limit and recovery state | local supervision; never outside-in client-path recovery |
| `vpn_backup_*` | producer-published stage and restore timestamps/results | no inference from a timer, configured remote, repository ID or process state |
| `vpn_observability_expected_target` | reviewed expected inventory | desired coverage, independent of currently arriving series |
| `vpn_observability_evidence_state` | freshness/source/pipeline and canonical liveness adaptation | one-hot bounded state; stale, missing and unknown never become healthy |
| `vpn_protocol_probe_*` | per-protocol authenticated sentinel probe: success gauge, observed timestamp and cumulative latency histogram, labels `protocol`, `node`, `vantage` | adapted from published liveness evidence; a stale or `unknown` verdict publishes no success value, and `ObservabilityProtocolProbeStale` fires when a series stops for more than twice the evidence window; `ObservabilityProtocolProbeFailing` fires when the success value stays 0 for three evidence windows after the last success leaves the current window |
| `vpn_awg_handshake_*`, `vpn_awg_peers*` | opt-in AmneziaWG exporter (`amneziawg_handshake_exporter_enabled`, default `false`): total peers and peers with a fresh handshake | aggregate counts only; no peer key, address, interface or per-peer series |
| `vpn_hysteria_traffic_*`, `vpn_hysteria_*_bytes_total`, `vpn_hysteria_online_connections` | opt-in Hysteria2 exporter (`hysteria_traffic_stats_enabled`, default `false`) over the loopback Traffic Stats API | summed bytes and connection count only; no user identifier |
| `vpn_field_report_*` | opt-in subscription-host ingest of anonymous client field reports: attempts and failures by `protocol`, `failure_stage`, `network` (SIM operator `<MCC>-<MNC>`, hint ASN `as<number>`, `other` or `unknown`), `country`, `server_ref`, post-handshake stalls by `protocol`, direction, end mode, bytes bucket and `network`, a latency histogram by `protocol`, accepted reports, accepted reports by `protocol` and `network`, reports scaled to the per-report cap and dropped buckets | unauthenticated client input behind a shared cohort token: a token holder can skew them within the per-report attempts cap (`max_attempts_per_report`) and the distinct-report floors; the ingest keeps no report, address or token |

The checked alert catalog is rendered from `observability-alert-rules.yml.j2` and `observability-expected-target-rules.yml.j2`. It covers watchdog evidence and unresolved recovery, backup freshness/stage failure/restore readiness, the synthetic pipeline watchdog, required-family or expected-target absence, target staleness, source identity mismatch, and control-plane resource/pipeline health. Generated required-family alert names bind the exact expected target, role and family. A missing series stays an absence incident; it is not a resolved notification. `ObservabilityBackupStageFailed` alone inhibits its derivative stale-evidence alert for the same node and component.

### Field-report alerts and the network-block decision

Two rules read the field-report families. Both label the stream `node="field-reports"`, because reports from every subscription host of the environment count together. Thresholds are `observability_control_plane.field_report` keys with defaults that favour silence:

| Rule | Fires when | Defaults |
|---|---|---|
| `FieldReportClientFailureRatioHigh` | the client failure ratio for a protocol and ASN exceeds `failure_ratio` over `window` with at least `min_attempts` attempts and `min_reports` distinct reports, for `hold` | `0.5`, `1h`, `50`, `5`, `15m` |
| `FieldReportNetworkBlocked` | the same ratio exceeds `block_ratio` with at least `block_min_attempts` attempts and `block_min_reports` distinct reports over `block_window`, and every configured probe for that protocol has a fresh successful result, for `block_hold` | `0.5`, `100`, `10`, `1h`, `30m` |

The evaluator publishes the configured probe roster. The collector sets `vpn_protocol_probe_complete_until_seconds` to the oldest successful probe's expiry for each protocol. A missing, failed, or expired probe prevents a new `FieldReportNetworkBlocked` alert. The client failure alert can still fire. Its labels add the network's dominant `country`; its annotations carry `stage_mix` (the three largest failure stages for that network over the window, or `none`), `stall_shape` (the [top post-handshake stall shapes](ripdpi-bundle.md#client-field-report-v2)) and `rotation_hint`.

Decision flow: the alert is advisory. Read `stage_mix`, `stall_shape` and `rotation_hint` ([runbook](../how-to/monitoring-alerts.md#field-report-network-block)), export the active alerts (Alertmanager `/api/v2/alerts` or Prometheus `/api/v1/alerts` JSON) through the approved operator path, and run `scripts/fleet-rotate.sh --plan FILE --dry-run --block-hints ALERTS.json`. PLAN mode prints each hint beside the plan and changes nothing; `--block-hints` without `--dry-run` is refused. Any rotation stays a separate operator decision under `fleet-health-rotation`.

Before deployment, validate the manifest, expected inventory, rendered rules and templates together. A Prometheus query result proves central evaluation; it does not prove a sender captured current input or that Telegram delivered a message.

Producer timestamps and bounded validity deadlines determine evidence freshness; a new exporter scrape cannot renew a frozen textfile. Adapter completion has its own freshness boundary. Missing or future timing evidence remains unavailable. Expected-target presence follows its reviewed required families, and required service expectations follow the enabled node profile. An absent required unit is missing evidence, separately from an observed inactive or failed service.

## Retention

Every observability data class has one finite retention. The values below are the rendered defaults; `tests/unit/test_observability_retention.py` fails when a row is missing, says unlimited, or differs from the rendered Prometheus, vmagent, journald or logrotate configuration. Change a value through its role variable and this table together.

| Data class | Bound | Value | Enforced by |
|---|---|---|---|
| Prometheus TSDB | time | `7d` | `observability_control_plane.tsdb_retention_time` as `--storage.tsdb.retention.time` |
| Prometheus TSDB | size | `1GB` | `observability_control_plane.tsdb_retention_size` as `--storage.tsdb.retention.size` |
| vmagent sender queue | size | `536870912 bytes` | `observability_agent.queue_max_disk_bytes` as `-remoteWrite.maxDiskUsagePerURL`; the oldest blocks are dropped and counted when it is full |
| Collector relay queue | size | `67108864 bytes` | relay `-remoteWrite.maxDiskUsagePerURL`; used only for in-memory blocks flushed on a graceful stop |
| Service logs | time | `7 daily rotations` | `logrotate-xray.j2` and `logrotate-nginx.j2` (`daily`, `rotate 7`) |
| Journal | time | `14day` | `monitoring.journald_max_retention` as `MaxRetentionSec` |
| Journal | size | `1G` | `monitoring.journald_system_max_use` as `SystemMaxUse` |
| Field-report raw report | time | `none` | no raw report store exists; the ingest (`vpn-field-report.service`) keeps the body in memory, aggregates it and discards it, and nginx buffers the body in memory (`client_body_buffer_size` equals the size limit) |
| Field-report aggregates | time | `7d` | stored only as Prometheus series, so they inherit the TSDB retention |

Retention cleanup is not part of disabling a role: disable keeps the TSDB, queues and journals until their own bounds expire them.

## Independent Kuma monitoring and Telegram evidence

Kuma 2.5.9 is pinned to scanned architecture-specific child manifests in role defaults. The build source is `images/observability-kuma`; the publisher records the separate provenance index. Production and test images share the scan gate, with distinct stable categories for the observer architectures. The private panel image omits unused notification tooling. Restore admits the exact current image and the explicitly retained previous image for that architecture. The retained previous image is the one that the production observer runs, not the last one pinned on `main`: rotation refuses any other running image. A new image pin therefore leaves `previous_image_references` unchanged until that image is deployed. Its UI is host-loopback only on port 13001, reached through an already approved authenticated operator path. The private HTTPS 9444 vhost permits exact enrolled source addresses and GET push paths only: no UI, setup, websocket administration, metrics, status pages or query parameters. TLS verifies the private IP SAN. Token-bearing access/error/application logging is disabled.

Use upstream authenticated UI setup and monitor configuration; do not edit SQLite or add an unapproved provisioning client. Create N node monitors and one pipeline monitor in panel-only mode: four for the accepted three-node fleet. Only Telegram mode adds one delivery monitor, for N+2 monitors total (twelve maximum). Set distinct cryptographically random 20–128-character URL-safe tokens using the authenticated monitor editor; do not keep a shorter autogenerated default. Save tokens under their exact `node_id`/`kind` SOPS bindings. Only in Telegram mode, configure native Telegram with a separate secondary bot, not the primary token. Missing authority to issue that token blocks that mode. It does not add a bot requirement to panel-only operation.

Node/pipeline producers run every 60 seconds. Configure their Kuma interval to 120 seconds, retries one and retry interval to 30 seconds. One missed producer run then stays pending and sends no notification; two missed runs reach `Down` about 151 seconds after the last push. Observe the <=180-second down bound at different scheduler phases. Delivery runs every five minutes; configure 540-second interval/retry interval, retries zero, and observe <=600 seconds. Disable upside-down/maintenance for acceptance. Repeat notifications use failed check counts (three), not seconds, and require observed pinned-runtime evidence. Never-started monitors are part of acceptance.

A node checks its own declared local services and sends directly to Kuma. The collector never synthesizes another node's heartbeat. Panel-only pipeline success requires fresh expected node scrapes and successful recent rule evaluation. Telegram mode additionally requires Alertmanager visibility and a newly consumed synthetic rule-to-relay receipt. Only Telegram-mode delivery success requires a real relay edit with advancing sequence and a real send receipt younger than 26 hours; a new silent send occurs daily. An edit is not proof of the send path. A send-only failure can take 26 hours plus the delivery detection window to appear. API acceptance is not human receipt.

Push requests load tokens through systemd credentials, verify TLS, use bounded timeouts, disable redirects/proxies and require exactly the expected JSON acknowledgement. Stale receipts, missing targets and failed local checks withhold success. Token possession can forge freshness; private ingress and rotation reduce but do not eliminate that risk. Kuma 2.5.9 does not let you edit the token of an existing push monitor: copy the token Kuma generated into SOPS instead of choosing one, and rotate a token by recreating its monitor.

In Telegram mode, the surviving primary route reports observer/push failure as external coverage unavailable, not confirmed VPN failure. Healthy process status is not proof of working alert evaluation or Telegram delivery. Both routes share Telegram; both observer and collector loss cannot guarantee notification. Shared private-network loss remains a common-mode dependency. Authenticated external client-path quorum remains unchanged; missing witnesses remain unknown/stale.

### Telegram message template

The default Kuma text does not show what a monitor proves. In each monitor, set **Description** to the matching row, and use the alias of the node as the monitor name:

| Monitor | Description |
|---|---|
| node | Node heartbeat missing: the host is down, a declared local service is inactive, or the path to the observer is broken. |
| pipeline | Collector pipeline heartbeat missing: node samples are not current or rule evaluation stopped. |
| delivery | Delivery heartbeat missing: the primary relay could not send or edit its canary, so primary alerts can be lost. |

In the secondary Telegram notification, enable the custom template, set the parse mode to HTML and paste this template. Kuma escapes values only for MarkdownV2, so the template escapes every value itself:

```liquid
{% if heartbeatJSON %}{% if heartbeatJSON.status == 0 %}<b>DOWN</b>{% else %}<b>UP</b>{% endif %}{% else %}<b>TEST</b>{% endif %} <code>{{ name | escape }}</code>{% if monitorJSON.description %}
{{ monitorJSON.description | escape }}{% endif %}{% if heartbeatJSON %}
<b>Signal:</b> {{ heartbeatJSON.msg | escape }}
<b>At:</b> {{ heartbeatJSON.localDateTime | escape }} ({{ heartbeatJSON.timezone | escape }}){% endif %}
```

The Kuma **Test** button has no monitor or heartbeat, so it sends only `TEST` and the placeholder name. This UI setting is stored in the Kuma database and does not come from Ansible.

## Backup, restore and upgrades

Kuma data, VPN restic repositories and the operator kit have separate backup scopes. A successful observer recovery does not prove that node configuration, Terraform state or operator credentials can be recovered. Verify the [operator-kit offsite copy](../how-to/fleet-maintenance.md#seal-and-verify-the-operator-kit) separately. The [deployment snapshot](deployment-status.md) records the dated service-wide results; it does not replace fresh operational checks.

Protect the live Kuma database as secret material; SOPS does not encrypt it. Daily quiesced backup captures the whole data directory including WAL state, encrypts directly with age to separate existing owner-controlled storage and records the matching image digest and ciphertext checksum. Preserve the previous database and image before upgrades. Container rollback alone cannot roll back a database migration.

Backup records private restart intent before quiescing an active observer. Graceful cleanup and the locked systemd post-stop recovery restore that prior state after interruption; failed recovery retains intent for inspection. Disable and rotation stop the backup timer and wait for backup recovery before their final observer action. A previously inactive observer stays inactive.

The restore helper requires an explicitly provisioned systemd age-identity credential and a selected backup ID. This is an on-demand operator credential, not a persistent identity on the observer. Provision it for the authorized restore window, remove it afterwards and verify that no restore instance is active. The idle template can retain its credential reference while the private identity file remains absent. It restores into a new private directory, rejects traversal/links/special files, and verifies an isolated instance with no network or published ports. Thus notifications cannot leave the restored instance. Retain both datasets; do not run original and restored monitors with outbound access simultaneously. Activate restored data only after exact-host and credential approval.

### Scheduled download and SQLite recovery

Opt in with `observability_kuma_recovery.enabled` and explicit private bucket, reader addresses, operator public recipients and maximum backup age. Supply a separate Kuma-only age identity and a native storage key restricted to `kuma/` with exactly `listBuckets`, `readBucketEncryption`, `readFiles` and `writeFiles`. The controller verifies the identity and actual provider grant before it sends credentials to the observer. The observer never receives the operator-kit key.

The daily recovery job uploads the latest completed encrypted backup, downloads its exact object ID, verifies private access, authenticates decryption and compares the full restored manifest. It checks SQLite integrity and the required application tables with WAL included. It uses only an isolated owned directory; it does not start a second application or change the live data. The separate on-demand restore above remains the application startup test.

Create a fresh backup after changing its recipient. Scheduled recovery rejects old-recipient, stale or incomplete backup metadata. Keep the old local recovery identity for historical backups. Success is published only after temporary data is removed. Failed service exit also runs cleanup. Disable quiesces the job and removes only its admitted credentials and units; it retains encrypted backups.

Set `observability_push.require_observer_recovery` on the collector pipeline. Only explicit exact Tailnet readers can fetch `/internal/recovery` on the private observer endpoint. A failed check or backup/verification older than 26 hours prevents a success heartbeat. An unchanged healthy result sends no extra notice.

## Finite maintenance silences

Alerting requires `observability_control_plane.alerting.silence_gateway.enabled` and dedicated gateway authorities in `observability_secrets.silence_gateway`. Bind the existing private role-vars mapping to the SOPS fields instead of copying credential values. For example, the `alerting.silence_gateway` value in the complete control-plane vars document can be:

```yaml
silence_gateway: >-
  {{ observability_secrets.silence_gateway | combine({
      'enabled': true, 'listen': '127.0.0.1:19094',
      'environment': 'staging', 'max_ttl_seconds': 14400}) }}
```

The role uses a fixed private configuration root and loopback-only gateway; Alertmanager's underlying API requires a separate client certificate held only by the gateway. Sender credentials cannot create or delete silences. A named operator may delete only silences it created. The default maximum TTL is four hours, bounded by the configured policy.

Create a mode-0600 JSON request in an owner-controlled directory. Its exact fields are `schema_version: 1`, a technical-slug `reason`, UTC `starts_at` and `ends_at`, and `matchers`. Matchers require the configured `environment` and at least one exact `node` or `policy`; optional allowed stable labels further narrow the scope. Do not use `node_id`, regex matchers, an owner field, tokens, free-text diagnostics or an indefinite end time in this file.

Expected-target alerts use this same environment. A maintenance silence can therefore match missing-family, stale-evidence and source-identity alerts for its exact node. On a Telegram flood response, the relay reads JSON `parameters.retry_after`. It retries within the current webhook only for a wait of at most five seconds; a longer wait returns delivery failure and leaves the next attempt to Alertmanager.

```sh
export OBSERVABILITY_SILENCE_OWNER="operator"
export OBSERVABILITY_SILENCE_REQUEST="/owner/private/path/maintenance.json"
make observability-silence-create

# Use the UUID returned by the successful create operation.
export OBSERVABILITY_SILENCE_ID="<returned-uuid>"
make observability-silence-delete
```

`make deploy` and the device-lifecycle rotation can also create a finite coverage-only silence for the node under change through the same gateway and owner token; see [coverage silence during the transport restart](../how-to/deploy.md#coverage-silence-during-the-transport-restart). That path keeps exact-host, collector-capability and environment admission but does not bind the collector topology to the deploy's source revision, because a deploy usually runs newer source.

These explicit mutation commands use the already-selected exact inventory host and environment. They do not deploy, alter metrics, reset incident times, or claim recovery. Alertmanager expires a silence at its finite end even if the gateway is temporarily down. The private bounded audit retains categorical creation, expiry and deletion records without bearer tokens. A successful API response is not the required real alert delivery/expiry staging evidence.

## Migration and acceptance

1. Complete local schema, render, unit, security and full repository gates.
2. With exact-host access permission, measure collector and observer admission, verify private connectivity/runtime/backup storage and record matched VPN baselines.
3. With deployment and credential authority, configure the independent observer with N+1 real monitors for panel-only mode or N+2 for Telegram mode. Verify private UI/ingress separation, persistence and encrypted isolated restore. Telegram mode also requires the actual secondary human receipt.
4. Deploy the collector and node agents serially on existing hosts. Require qualified heartbeats and fresh expected-target metrics after each.
5. Perform explicitly scoped missing-push, collector, observer, stale-receipt, revoked/wrong-SAN, token-rotation, storage and recovery drills. Verify primary observer-loss alerting and secondary collector-loss alerting separately.
6. Compare three matched baseline/enabled authenticated VPN runs: median throughput loss <=5%, p95 latency increase <=10%, no attributable new connection failures or VPN restarts. Unresolvable noise is unverified.
7. Request cutover only after the agreed failure/recovery and operator acceptance. Human notification receipts apply only when the selected mode sends notifications. Do not disable or delete working old routes or their secrets automatically.

Collector rollback uses the retained exact generation and digest-bound private manifest. Agent rollback is reviewed reconvergence; monitoring-only disable stops its units without touching VPN configuration or deleting retained data. Kuma rollback requires a matching verified database/image pair. Failed authority restoration retains its private recovery snapshot and blocks later publication; do not delete it or blindly restart services.

Keep local source, local disposable runtime, hosted CI, host admission, API receipts, human notification, and authenticated client evidence separate. Mock/fixture results never establish resource admission, real scheduler timing, Telegram delivery, VPN non-regression or live cutover. No step or feature closes while its named required evidence is missing. The earlier dedicated-staging task is cancelled; its cancellation is not acceptance.

## Retained dedicated-staging cleanup only

The old three-provider resources and their private cleanup journal, if any, remain governed by the existing sealed destructive-action workflow below. This does not authorize creating dedicated hosts or resuming the retired deployment/acceptance topology. Do not reinterpret its prior receipts as acceptance of co-hosted monitoring.

A retained acceptance journal follows these restore rules. The controller restores a failed or interrupted row before any later row. When that restore fails, the journal keeps the row current and the next invocation tries the restore again. The canary sender, primary bot and secondary bot rotation rows have no automatic restore. When one of them fails, the controller stops with `<row>: no automatic restore; node needs manual restore` and keeps the row current, so that journal cannot advance. Restore or recreate the node manually. A new run needs a new manifest, new approvals, a new journal and a new receipt directory. The candidate activation and rollback rows restore the last-known-good control-plane generation only when it is not current.

### Guarded provider cleanup

Cleanup is a separate post-evidence transaction. First create a private scope snapshot from the terminal acceptance journal, review its delete-only plans, then seal it with a fresh private approval whose scope digest closes the rollback/retention window. Only the sealed manifest may be passed to the run target. The guard is fixed to staging UpCloud, Hetzner and Scaleway roots; it rechecks clean source, account/project, state digest, complete Terraform address set, provider identities and every reviewed plan before the first delete. Final success requires independently authenticated 404 absence for every addressable resource. Do not retire local recovery material until the redacted receipt says `provider-absence-verified`; a missing approval or partial outcome keeps it retained.

The destructive approval passed to `seal` has exactly: `schema_version`, `task_id`, `change`, `snapshot_sha256`, `source_revision`, `deployable_digest`, `acceptance_journal_sha256`, `scope_sha256`, `approval_id`, `approved_at`, `expires_at`, and `rollback_retention_closed: true`. Its hashes are copied from the reviewed snapshot, never recomputed from hand-entered resource IDs. Use the Make preparation surfaces in order:

```sh
make observability-staging-cleanup-snapshot \
  OBSERVABILITY_STAGING_CLEANUP_JOURNAL=/owner/private/run/journal.json \
  OBSERVABILITY_STAGING_CLEANUP_SNAPSHOT=/owner/private/run/cleanup-snapshot.json
make observability-staging-cleanup-seal \
  OBSERVABILITY_STAGING_CLEANUP_SNAPSHOT=/owner/private/run/cleanup-snapshot.json \
  OBSERVABILITY_STAGING_CLEANUP_APPROVAL=/owner/private/run/destructive-approval.json \
  OBSERVABILITY_STAGING_CLEANUP_MANIFEST=/owner/private/run/cleanup-manifest.json
make observability-staging-cleanup-validate \
  OBSERVABILITY_STAGING_CLEANUP_MANIFEST=/owner/private/run/cleanup-manifest.json \
  OBSERVABILITY_STAGING_CLEANUP_JOURNAL=/owner/private/run/journal.json
make observability-staging-cleanup \
  OBSERVABILITY_STAGING_CLEANUP_MANIFEST=/owner/private/run/cleanup-manifest.json \
  OBSERVABILITY_STAGING_CLEANUP_JOURNAL=/owner/private/run/journal.json \
  OBSERVABILITY_STAGING_CLEANUP_RECEIPT=/owner/private/run/cleanup-receipt.json
```

Operator drills supply required node, evidence and verified controller-source fields. Each drill uses a unique technical policy nonce and waits for an authenticated, exact-start relay send receipt before resolution. The result `api-delivered` proves API acknowledgement, not human receipt. The receipt is memory-only and restart clears it; a missing receipt fails the bounded drill. With `OBSERVABILITY_DRILL_RECEIPT=<new private path>`, the drill also writes a delivery receipt: a `deliveryReceipt` record of `contract/observability-evidence.schema.json` with the alert name, the UTC send time and the Telegram message id, and nothing else, so the bot token and chat id cannot enter it. The path must not exist and its directory must exist; both are checked before the notification is sent, and the file is created owner-private and never replaced. The drill refuses to write a receipt when the relay's drill receipt carries no Telegram message id; the current relay does not report it yet, so a staging run cannot produce a receipt until the relay reports the id (related backlog item: [Make Telegram alert messages readable and actionable](../backlog.md#make-telegram-alert-messages-readable-and-actionable), was `MON-1794126016474351`).

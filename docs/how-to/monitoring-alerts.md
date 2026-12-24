# Runbook — monitoring alerts

> **Status:** Current · **Type:** how-to · **Tier:** CORE

## Purpose and scope

Find what a primary Telegram alert means and what to check first. Each alert links to the section below that has the name of its `incident_family`. For loss of service, use the [incident matrix](incident.md#decision-matrix).

## Authorization

Commands that use inventory, SSH or decrypted secrets need authorization for this environment and node before they run ([decision boundaries](../../AGENTS.md#decision-boundaries)). An alert does not supply this authorization.

## Alert families

### observability-pipeline

Synthetic rule-to-relay freshness receipt. It proves that rule evaluation reaches the relay.

First check: No action. This is the synthetic delivery canary.

### observability-external-coverage

An independent heartbeat producer stopped reporting success. The VPN can be healthy, but no independent signal shows it.

First check: Open the private Kuma panel and find the monitor that is down. VPN state is unknown until coverage returns.

### observability-delivery-loss

The sender or the collector relay discarded telemetry. Monitoring history has a gap for this period.

First check: Run make observability-status. Check the sender queue and collector disk. History has a gap for this period.

### node-cpu

Sustained CPU use is above the warning ratio.

First check: Find the top process on the node. If a VPN service is the cause and load stays high, move clients or add capacity.

### node-memory

Available memory is below the warning ratio.

First check: Find the largest process on the node. Low memory can cause out-of-memory kills of VPN services.

### node-swap

Swap use is above the warning ratio for the hold period.

First check: Find the process that uses the memory. Sustained swap use slows tunnels.

### node-disk

Free space on the root filesystem is below a threshold. At the critical threshold, services can fail to write.

First check: Free space on the root filesystem. Check the journal, the metrics queue and old releases.

### node-inodes

Free inodes on the root filesystem are below a threshold.

First check: Find the directory with the most files on the root filesystem and remove stale files.

### required-service

Fresh telemetry shows that a service required by the node profile is not active.

First check: Read systemctl status and the journal for the named service. If the fault stays, redeploy or replace the node.

### required-service-evidence

A service required by the node profile has no systemd evidence. Its health is unknown.

First check: Service health is unknown. Run make verify for this node, then check the node exporter systemd collector.

### node-clock

The node wall clock differs from the control-plane evaluation time. Clock skew breaks TLS and alert freshness.

First check: Check time synchronization on the node with timedatectl.

### certificate-expiry

A managed certificate is inside its expiry warning or critical window.

First check: Renew the certificate named by role. Use make check-certs for transport certificates and make observability-rotate for observability-sender.

### certificate-health

The certificate expiry collector failed, so expiry data is not current.

First check: Expiry data is missing. Read the journal of observability-agent-health-adapter.service on this node.

### node-network

A network interface reports sustained receive or transmit errors.

First check: Check interface counters on the node. If errors continue, contact the provider or replace the node.

### node-filesystem

The root filesystem is read only. This usually shows a disk fault.

First check: Do not repair in place. Replace the node with the recreation procedure.

### service-restart-loop

The watchdog made its hourly limit of restarts on this node. The count covers all services and all attempts, including successful ones.

First check: Read the watchdog journal on the node to see which services restarted and why.

### detector-health

A detector failed to collect data or stopped updating its results.

First check: Find which detector metric failed, then read the journal of that unit on the node.

### detector-input

Detector input advances, but no line matches a known policy event. The log format can have changed.

First check: Read the policy-ratelimit journal on the node and check for a log format change after a release.

### detector-error

A detector reports input errors.

First check: Find which detector metric reports errors, then read the journal of that unit on the node.

### tcp-stall

Established connections on a public listener hold unsent or unacknowledged data, or unread received data, and make no progress for the stall window (60 seconds by default). The count has only protocol (listener class p0, p1) and state (unacked, unsent, unread) labels. A client that vanished without a reset also counts until the kernel gives up, about 15 minutes, so the alert waits 20 minutes of a continuous nonzero count; a count that stays above zero that long points to repeated post-handshake stalls.

First check: Read vpn_tcp_stalled_connections by protocol and state on the node. A count that stays above zero for several minutes points to a post-handshake stall on that listener.

### detector-events

A security or reachability detector crossed its event threshold.

First check: For probing events run make probing-summary with IP of this node. For burn failures run make burn-check. Then use the incident matrix.

### protocol-probe

The authenticated probe for one protocol, node and vantage stopped reporting for more than twice the evidence window. The health of that protocol is unknown, not healthy; the other protocols and vantages keep their own series. The AmneziaWG handshake and Hysteria2 traffic exporters report their failures through detector-health.

First check: Check the liveness sentinel for this vantage and the published evidence. Do not treat the protocol as healthy.

`ObservabilityProtocolProbeFailing` uses the same section. The probe reports a result, but the result is a failure for more than three evidence windows from one vantage. A probe that the sentinel marks `unknown`, for example because its control probe failed, does not raise this alert. A sentinel fault with the verdict `error` does raise it.

First check: Read the sentinel verdict for this protocol. If the other protocols pass, run make verify for the node, then use the incident matrix.

### field-report-failure

Opt-in client field reports show that more than the configured share of attempts for one protocol failed in one network (the `network` label: a SIM operator `<MCC>-<MNC>` or a server-hint ASN `as<number>`) over the window, with at least the configured number of attempts and of distinct reports. The reports are unauthenticated client input: they are anonymous aggregates under one shared cohort token, so any token holder can send them. The ingest caps the attempts that one report adds and the alert needs several reports, which bounds but does not remove that skew. The ratio alone does not show whether the server or the network path is at fault.

First check: Compare with the protocol probe for this protocol. If the probe is healthy, read the failure stages for this network before you rotate.

### field-report-network-block

The sentinel probe sees the protocol healthy on every node and vantage, while client field reports from one network (the `network` label: a SIM operator `<MCC>-<MNC>` or a server-hint ASN `as<number>`) fail above the block ratio with at least the block attempts floor and the block report floor for the hold time. The folded values `other` and `unknown` never raise this alert, because they name no single network; the failure-ratio alert still counts them. The network blocks this path; the server is not down. The client side of this evidence is unauthenticated input under one shared cohort token: confirm it from a second source, such as a device in that network or a liveness run from its vantage, before you rotate. `stage_mix` lists the three largest failure stages for that network, `stall_shape` lists the two largest post-handshake stall shapes (direction, end mode and bytes bucket), and `rotation_hint` names the advisory action. Thresholds are in `docs/reference/observability-operations.md`.

First check: Read stage_mix, stall_shape and rotation_hint, then run fleet-rotate in PLAN mode with --block-hints. You decide on any rotation.

### producer-evidence

A node or collector adapter has not published valid evidence. Monitoring health is unknown for this source.

First check: Monitoring data is unknown here. Run make observability-status and check the agent units on the node.

### watchdog-evidence

Watchdog results are missing or stale.

First check: Check the watchdog timer and journal on the node.

### watchdog-recovery

A service failed its watchdog check at least `fail_threshold` times in a row, or it failed again in the hour of a restart. Local recovery did not restore it. The watchdog can have used all its restarts, or it can have made none: it does not restart a service for a failed transport round trip or an invalid configuration. The alert stays active until a check passes.

First check: Run make verify for this node, then decide to repair or replace it.

### backup-evidence

Backup results are missing or stale.

First check: Check the backup timer and journal on the node.

Recovery from a backup is in the [restore runbook](restore.md).

### backup-stage

A stage of the backup job reported failure.

First check: Read the backup unit journal on the node and repair the failed stage before the next run.

Recovery from a backup is in the [restore runbook](restore.md).

### restore-readiness

The isolated restore drill result is stale, so restore readiness is not proven.

First check: Check the restore drill timer and journal on the node.

Recovery from a backup is in the [restore runbook](restore.md).

### expected-target-family

A required metric family is absent for an expected target. This alert notifies only when the target still publishes another required family. When the target publishes none, the expected-target-absence alert replaces it.

First check: Run make observability-status. Check that the agent on this target publishes the named family.

### expected-target-absence

An expected target publishes none of its required metric families.

First check: The target sends no data. Check its agent and its private path to the collector.

### target-evidence-freshness

Evidence from an expected target stopped updating.

First check: Check the agent and adapter timers on this target.

### source-identity

The node manifest reports a source revision or deployable digest that differs from the expected candidate. The node's agent takes the expected candidate from the clean checkout of its last `make observability-deploy` or `make observability-rotate`; `make deploy` does not change it. A rollout causes this alert until you rotate the agent from the deployed checkout. `make verify` compares the node with your current checkout only, so it does not clear this alert.

First check: Expected during a rollout. After the deploy, run make observability-rotate for this node from the deployed checkout.

### control-plane-health

Control-plane capacity or the expected-target pipeline is unhealthy.

First check: Run make observability-status. Check collector disk use and the expected-target adapter.

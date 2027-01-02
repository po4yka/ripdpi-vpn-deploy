# 0012 — Observability and XHTTP frontend decisions

> **Status:** Current · **Type:** decision · **Tier:** TACTICAL

Status: Accepted — 2026-12-04

## Context

This record covers three roles: `nginx-xhttp`, `observability_agent` and `observability_control_plane`. [The tiering decision](0002-role-and-doc-tiering.md) and `ansible/role-tiers.yml` classify `nginx-xhttp` and `observability_agent` as CORE and `observability_control_plane` as TACTICAL. Most decisions below belong to the control plane, so this record uses the TACTICAL tier. The tier of each role does not change.

Before this record, the decisions below existed only as source comments. The repository comment ban removed those comments. The code that they explained remains. Decisions that [the observability reference](../reference/observability-operations.md), [the monitoring alert runbook](../how-to/monitoring-alerts.md) or [the subscription plane reference](../reference/subscription-plane.md) already records are not repeated here.

## Decision

### XHTTP frontend

#### The slashless XHTTP path answers 404

Each XHTTP frontend declares an exact `location = <path>` that returns 404 beside the prefix `location <path>/`.

Reason: without the exact location, nginx answers the slashless path with a 301 redirect to the prefix. That redirect tells a probe that the prefix is routed.

Applies to: `ansible/roles/nginx-xhttp/templates/site.conf.j2`.

#### The public TLS renewal unit allows only mount namespaces

`vpn-public-tls.service` sets `RestrictNamespaces=mnt`.

Reason: the guarded nginx publication that renewal runs uses only mount namespaces. It validates the candidate under `unshare --mount` and checks the adopted nginx through `nsenter --mount` into the nginx main process. No other namespace type is necessary.

Applies to: `ansible/roles/nginx-xhttp/templates/vpn-public-tls.service.j2`.

#### The routing-list refresher can reach loopback

`vpn-routing-lists.service` denies link-local, RFC 1918, `100.64.0.0/10` and `fc00::/7` destinations with `IPAddressDeny`. It does not deny loopback.

Reason: the refresher follows HTTPS redirects from an untrusted feed, and the deny list keeps such a redirect away from link-local, private and shared-address services. The local DNS stub listens on loopback, and the refresher must resolve feed names through it, so loopback stays reachable.

Applies to: `ansible/roles/nginx-xhttp/templates/vpn-routing-lists.service.j2`.

### Sender queue transactions

#### A startup-only journal still requires a prepared queue

When `startup.json` exists, the guard treats it as a queue transaction even when no `pending.json` file publication journal exists. It requires `queue-snapshot.json` in phase `retained`, `restored` or `aborted`, and otherwise refuses with `sender-startup-not-prepared`.

Reason: a sender start changes the native queue even when no file was published. Recovery must resolve the queue snapshot before it accepts the start.

Applies to: `ansible/roles/observability_agent/files/observability_runtime_accept.py` (`guard`).

#### Restore checks staged authority, then empties the candidate queue

In the `retained` phase, `restore` first compares the identity of the earlier staged restore store with the recorded `store_identity` and clears that staged restore. Only then does it remove the live candidate queue tree, and only then does it write the restored bytes.

Reason: a replaced or foreign store must refuse before the live candidate is emptied. Removing the candidate before writing keeps at most two copies of the queue, the working queue and the snapshot. Each fits 1 GiB under the 2 GiB admission budget; a third copy does not fit.

Applies to: `ansible/roles/observability_agent/files/observability_runtime_queue.py` (`QueueSnapshot.restore`).

#### A resumed restore accepts children already owned by the agent

The staging tree check accepts either the transaction UID or the agent UID as the owner of staged children.

Reason: an interrupted restore can leave children that it already changed to agent ownership. Refusing them would block the resumption.

Applies to: `ansible/roles/observability_agent/files/observability_runtime_queue.py` (`staging_tree`, `clear_restore`).

#### Empty orphan directories are kept, bounded and never reused

`empty_orphans` keeps empty owner-private directories with the given prefix. It refuses more than 64 of them or more than 8 MiB of their metadata, refuses any one that holds data, and the caller allocates a fresh random name.

Reason: a process death between `mkdir` and the claim of its inode can leave only an empty private directory. Deleting or reusing it could race another transaction that owns it.

Applies to: `ansible/roles/observability_agent/files/observability_runtime_queue.py` (`empty_orphans`).

#### The expected source identity comes from the deploy checkout

`observability_agent_expected_source_revision` and `observability_agent_expected_deployable_digest` default to the `DEPLOY_SOURCE_REVISION` and `DEPLOYABLE_SOURCE_DIGEST` environment of the clean operator checkout, not to a static variable.

Reason: an `observability-rotate` run after a rollout must declare the candidate that was actually deployed.

Applies to: `ansible/roles/observability_agent/tasks/main.yml`.

### Adapter and service failure output

#### A failure marker never replaces the original error

When validation fails, each adapter tries to write its bounded failure output. If that write also fails, the adapter ignores the second error, reports the original failure and exits with code 2.

Reason: a hostile or missing output directory can make even the bounded failure output impossible to write. A second `AdapterError`, `RendererError` or `OSError` would replace the original, already redacted validation result.

Applies to: `ansible/roles/observability_agent/files/observability-agent-adapter.py`, `ansible/roles/observability_control_plane/files/observability-control-plane-adapter.py`, `ansible/roles/observability_control_plane/files/observability-protocol-liveness-adapter.py`.

#### Failure logs carry fixed categories only

The sender readiness check exits with the fixed message `managed_sender_not_ready` and suppresses the exception chain (`from None`). The Telegram relay logs `str(exc)` only for `Refusal` and `DeliveryFailure`; for an `OSError`, and on the canary path also a `ValueError`, it logs the fixed category `local-io`. Every `DeliveryFailure` argument is a fixed label such as `upstream-busy` or `upstream-flood-wait`.

Reason: command arguments, the process environment, HTTP response bodies, the bot token and message content must never reach logs or tracebacks. `Refusal` and `DeliveryFailure` arguments are fixed non-secret labels; `OSError` text can carry paths or content.

Applies to: `ansible/roles/observability_agent/files/observability-agent-readiness.py`, `ansible/roles/observability_control_plane/files/observability-telegram-relay.py`.

### Control-plane runtime

#### Authority restore reads each target before it changes it

`restore` reads every recorded path through `self.read()` before it unlinks or replaces that path.

Reason: the read refuses a foreign-owned file or a symlink replacement before any overwrite.

Applies to: `ansible/roles/observability_control_plane/files/observability-authority-snapshot.py`.

#### The deadman snapshot contains no pipeline state

The `deadman` profile sets `PIPELINE_STATE` to an empty list.

Reason: replay and incident state must never move backward on restore.

Applies to: `ansible/roles/observability_control_plane/files/observability-authority-snapshot.py` (`main`).

#### The disk guard tolerates only vanished children

During the size walk, the guard ignores only `ENOENT` for a child path. Every other scan error, and an `ENOENT` for the data root itself, is fatal.

Reason: Prometheus compaction can remove a child after `os.walk` found it. No other error is expected.

Applies to: `ansible/roles/observability_control_plane/files/observability-disk-guard.py` (`allocated_bytes`).

#### An existing latch counts as latched

The guard ignores `FileExistsError` when it creates the latch.

Reason: an existing durable latch already prevents the receiver restart.

Applies to: `ansible/roles/observability_control_plane/files/observability-disk-guard.py` (`main`).

#### Probe latency buckets equal the client field-report buckets

`BUCKETS` in the liveness adapter holds the upper bounds 0.05, 0.1, 0.25, 0.5, 1.0, 2.5 and 5.0 seconds. These are the same bounds as `x-latency-bounds-ms` in `contract/client-field-report.schema.json`.

Reason: sentinel and client latency histograms must be comparable bucket for bucket. Change both together, and [the bundle reference](../reference/ripdpi-bundle.md) with them.

Applies to: `ansible/roles/observability_control_plane/files/observability-protocol-liveness-adapter.py`, `contract/client-field-report.schema.json`.

#### Completeness metrics need an evaluator roster

The liveness adapter emits probe completeness lines only when the evidence document contains `expected_probes`.

Reason: older evaluator output has no roster and cannot prove complete coverage.

Applies to: `ansible/roles/observability_control_plane/files/observability-protocol-liveness-adapter.py`.

#### The silence gateway forwards only the validated document

For an owner drill, the gateway parses the alerts, runs `validate_drill_alerts` and forwards `json.dumps` of the parsed list. It never forwards the raw request bytes of that request.

Reason: Alertmanager matches JSON field names without case sensitivity. Raw bytes could carry a field that differs from the field that was validated.

Applies to: `ansible/roles/observability_control_plane/files/observability-silence-gateway.py`.

#### Backend TLS uses a dedicated trust store

The gateway loads the backend CA into a fresh `SSLContext` from the exact `LoadCredential` path and loads no system roots.

Reason: `LoadCredential` exposes that path read-only inside the service's mount namespace. A fresh context trusts only the backend CA.

Applies to: `ansible/roles/observability_control_plane/files/observability-silence-gateway.py`.

### Telegram relay messages and canary

#### An unparseable timestamp shows as escaped text

If a timestamp does not parse, the message shows the escaped raw value. The relay does not refuse the alert.

Reason: a timestamp format surprise must not cost the alert itself.

Applies to: `ansible/roles/observability_control_plane/files/observability-telegram-relay.py` (`_clock`).

#### The first alert speaks for the Alertmanager group

The message head uses the labels and annotations of the first alert in the payload.

Reason: the head labels (`severity`, `environment`, `node`, `component`) are all keys of the Alertmanager `group_by`, so every alert in one group shares them. A change to `group_by` that removes one of them breaks this assumption.

Applies to: `ansible/roles/observability_control_plane/files/observability-telegram-relay.py` (`render_message`), `ansible/roles/observability_control_plane/templates/observability-alertmanager.yml.j2`.

#### A repeated canary evaluation timestamp is a valid duplicate

A canary with the same `evaluated_at` as the stored receipt returns without a refresh. An older one is refused as `canary-replay`.

Reason: Alertmanager repeats the canary group on the 15-second timer of the canary route. Prometheus changes `evaluated_at` at each 15-second rule evaluation and resends the alert after a 15-second resend delay. The two timers are not aligned, so a webhook can repeat the value of the previous one. An unchanged value is therefore an expected duplicate. It must not refresh the receipt, and it must not fail.

Applies to: `ansible/roles/observability_control_plane/files/observability-telegram-relay.py` (`pipeline`).

### Alert rules and relay relabelling

#### The push coverage selector omits the environment

`ObservabilityExternalCoverageUnavailable` selects push series by `node` and `kind` only.

Reason: senders label their own environment, so `node` and `kind` alone identify the push scope.

Applies to: `ansible/roles/observability_control_plane/templates/observability-alert-rules.yml.j2`.

#### Probe staleness reads a six-hour maximum

`ObservabilityProtocolProbeStale` computes probe age from `max_over_time(vpn_protocol_probe_observed_timestamp_seconds[6h])`.

Reason: the range keeps a vanished probe series for six hours. A stopped probe then ages and alerts instead of disappearing from the result.

Applies to: `ansible/roles/observability_control_plane/templates/observability-alert-rules.yml.j2`.

#### Optional adapters are identified by role and collector identity

`ObservabilityOptionalAdapterCompletionMissing` selects the adapter `role` and the collector `observability_push.node_id` in its `absent()` selector.

Reason: the ingress relay sets `node` to the identity of the sender. `role` tells the collector adapters apart, and `node` stops a series with the same `role` from another node from hiding a missing adapter. The `node` value that the adapter writes never reaches Prometheus, so a selector on that value would alert permanently.

Applies to: `ansible/roles/observability_control_plane/templates/observability-alert-rules.yml.j2`.

#### Computed annotations are bounded, never empty, and report only the window

`stage_mix` keeps the three largest failure stages and `stall_shape` the two largest post-handshake stall shapes (direction/end mode/bytes bucket). Both fall back to `none`. `stall_shape` filters with `> 0`.

Reason: the relay refuses an empty annotation or one longer than 160 characters. Field-report counters are retained, so a shape that did not grow in the window would otherwise appear as `=0` and report a stall that did not occur. The rule test expects only the shape that grew.

Applies to: `ansible/roles/observability_control_plane/templates/observability-alert-rules.yml.j2`, `ansible/roles/observability_control_plane/templates/observability-alert-rules.test.yml.j2`.

#### The systemd `name` label has its own keep rule

The relay checks the `name` label with a separate `keep` rule on `[__name__, name]`.

Reason: a label value can contain the `;` separator, which would defeat a joined `source_labels` regex over more labels.

Applies to: `ansible/roles/observability_control_plane/templates/observability-prometheus-relay-relabel.yml.j2`.

### Molecule evidence scope

#### The agent enabled scenario has no observer receiver

The agent's enabled scenario is an isolated sender fixture. It has no observer receiver, so a heartbeat failure is expected there.

Reason: only the control-plane enabled scenario proves real cohosted ingestion. This transport fixture never does.

Applies to: `ansible/roles/observability_agent/molecule/enabled/converge.yml`.

#### The fixture textfile parent has the production shape

The control-plane fixture creates `/var/lib/node_exporter` as `root:root` `0755` before the collector's sticky textfile directory.

Reason: snapshot parent validation refuses a sticky or writable ancestor, as it does in production.

Applies to: `ansible/roles/observability_control_plane/molecule/enabled/prepare.yml`.

#### The Kuma fixture endpoint proves transport only

The embedded HTTPS server in the fixture proves push transport. It never proves Uptime Kuma monitor behaviour.

Reason: this keeps the scope of the Molecule evidence exact. Observer monitor semantics need separate acceptance.

Applies to: `ansible/roles/observability_control_plane/molecule/enabled/prepare.yml`, `ansible/roles/observability_control_plane/molecule/enabled/tasks/bounded-runtime.yml`.

#### The pipeline test waits for a real cycle

The transport test starts only the node push by hand. It does not start the pipeline push; it waits up to 180 seconds for the timer-driven pipeline push to record a newer observation.

Reason: pipeline receipts are single-use. An immediate manual pipeline start can correctly refuse a receipt that its timer already consumed.

Applies to: `ansible/roles/observability_control_plane/molecule/enabled/tasks/bounded-runtime.yml`.

#### Queue pressure uses high-entropy labels

The test generates queue pressure with random base64 label values and never drains this disposable load.

Reason: high-entropy values make native chunks roll over without a change to the production sample limits.
Applies to: `ansible/roles/observability_control_plane/molecule/enabled/tasks/bounded-runtime.yml`.

#### The fixture raises the relay series budget

The fixture sets `relay_series_per_node` to 30000.

Reason: one enrolled identity replays the ten-node capacity workload (22,000 series) and the queue-pressure load. The relay's hourly series limit is the number of enrolled identities times this value, and the role default of 2200 is too small for that load.

Applies to: `ansible/roles/observability_control_plane/molecule/enabled/tasks/fixture-contract.yml`.

#### The relay forgery check runs before the failure-boundary tasks

The forged-payload `node` label assertion runs before the failure-boundary tasks.

Reason: those tasks leave the collector stopped.

Applies to: `ansible/roles/observability_control_plane/molecule/enabled/verify.yml`.

## Consequences

- A change to the XHTTP site template must keep the exact 404 location for every XHTTP path. A change to the renewal or refresher unit must keep the namespace and address restrictions and their loopback exception.
- A change to the sender queue transaction must keep the order: check staged authority, empty the candidate, then write. A change that adds a third queue copy breaks the 2 GiB admission budget. Orphan directories stay bounded and are never reused.
- A new adapter or relay code path must keep the original failure as the reported result and must log only fixed categories. A new `DeliveryFailure` or `Refusal` call site must use a fixed label.
- A change to the liveness adapter buckets must change the client field-report contract in the same change, or the two histograms stop being comparable.
- A change to the Alertmanager `group_by` must keep every label that the relay message head reads. A change to the canary route or rule interval must keep an equal `evaluated_at` a non-failing duplicate.
- A new computed annotation must stay nonempty and within 160 characters, or the relay refuses every alert that carries it.
- A new relabel rule must not join a free-text label with `;` in one regex.
- The Molecule scenarios prove only what this record states. Do not cite the agent scenario as ingestion evidence or the Kuma fixture as monitor evidence.

## Alternatives considered

- Forward the raw request bytes after validation: rejected, because Alertmanager reads field names without case sensitivity.
- Trust system roots for the gateway backend: rejected; a fresh context trusts only the backend CA.
- Check the `name` label inside a joined `source_labels` regex: rejected, because a value with `;` defeats it.
- Delete or reuse empty orphan directories: rejected, because that can race another transaction.
- Refuse staged children that the agent already owns: rejected, because it blocks the resumption of an interrupted restore.
- Raise the error of the failed failure-marker write: rejected, because it replaces the original redacted result.
- Refuse an alert with an unparseable timestamp: rejected, because it loses the alert.
- Start the pipeline push by hand and require it to succeed: rejected, because receipts are single-use.

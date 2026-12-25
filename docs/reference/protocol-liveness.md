# Protocol-level liveness and rotation

> **Status:** Current · **Type:** reference · **Tier:** — · **Reviewed:** 2026-11-05

Process state, a listening socket, and a bare TLS response do not prove that a real client can authenticate and carry traffic across a filtered path. Rotation uses a separate operator-side module that pulls authenticated data-plane probes from managed sentinels and requires sustained failure from a configured quorum. The local watchdog remains process supervision.

## Passive fleet inspection

`make inspect INSPECT_HOSTS=node-a,node-b` reads only those exact names from an existing generated INI inventory. Set `INSPECT_INVENTORY` and `INSPECT_KNOWN_HOSTS` to explicit existing files for an isolated operator context. No default fleet, wildcard expansion, Terraform, decryption, Ansible, bootstrap wait, protocol probe, watchdog, or restic command is involved.

Each host must declare `ansible_host`, `ansible_user`, `ansible_port`, and a private `ansible_ssh_private_key_file`. Inventory plugins and connection options are not evaluated. Keys and known-hosts files must be operator-owned; links, writable parents, SSH expansion tokens and whitespace-bearing SSH paths are rejected. A root-owned sticky temporary parent is allowed, but its selected child still must be owner-controlled.

SSH ignores user configuration (`-F /dev/null`), agents, proxy commands, multiplexing, forwarding and local commands. It never accepts a new key. Optional paired variables `inspection_transport_host` and `inspection_host_key_alias` select a direct transport and the original host identity; nonstandard ports use the existing `[identity]:port` pin. The alias is a name/address, not a bracketed known-hosts entry. Existing noninteractive sudo access to `/usr/bin/python3` is required; inspection does not grant it.

The collector runs from SSH stdin with Python `-I -B -S`. It reads root-owned bounded regular files, selected `systemctl show` properties and `ss -H -lntu`. AWG instance names come from the managed `awg-quick.target` dependencies. Reports contain no process arguments, journal, raw stderr, secrets or snapshot IDs. SSH accounting, audit records and access times may still change; no managed state is explicitly changed.

Versioned JSON separates services, listeners, deployed source and restore evidence. `observed` describes collection, not client connectivity. Exit 1 means a failed service, stale/unknown required observation, unavailable host or invalid report; exit 2 means invalid local input. All inputs are checked before contacting the first host. Connections have a 10-second connect and 30-second total deadline, without retries or fallback.

Latest backup freshness comes from the backup job's own stage marker (`backup-stage-status.json`): it is `observed` only when the local backup and its integrity check both succeeded within 36 hours, `stale` when either failed or is older, and `unknown` when the marker is absent or malformed. The marker carries stage results and times, never snapshot identities. A restore marker records its own source and snapshot time, not the newest backup. The restore drill runs weekly. Restore evidence is stale after 15 days, so one failed drill is repeated before the evidence expires; its snapshot is separately stale 36 hours after that window, because a drill restores a snapshot at most 36 hours old. Future evidence is unknown. `reboot_required` reports whether `/run/reboot-required` exists; it does not change the exit status, because automatic reboots are off and `make os-maintenance` owns the reboot. An active timer is not backup proof, and a local marker is not offsite restore proof. `make verify` remains **active** and its watchdog may restart services; use `inspect` when only observation is authorized.

## Fleet status and coordinated rotation

`make fleet-status HOSTS=upcloud:prod,vultr:standby` selects exact unique provider/environment pairs from the existing inventory. It reuses the strict inspection transport above, including Tailnet routing, public host identity and custom SSH ports. `FLEET_INVENTORY` defaults to `ansible/inventory/generated.ini`; `FLEET_KNOWN_HOSTS` defaults to `~/.ssh/known_hosts`. Neither Terraform discovery nor automatic host-key acceptance occurs. `scripts/fleet-status.sh --json` emits the same observations as structured output.

The table reports deployed source and local watchdog state instead of the old ASN/version/burn columns. Local watchdog success requires an active timer and a successful completed invocation within five minutes. A failed invocation remains unhealthy while its timer is active; missing, running or stale evidence does not become success. Client-path health stays `unknown`: passive collection does not authenticate VPN traffic, and a missing TCP/443 listener does not classify a UDP-only node as blocked.

`make fleet-rotate PLAN=...` and `vpnd fleet rotate --plan ...` require a versioned plan with an explicit health pool:

```yaml
schema_version: 1
id: replace-node-a
min_active: 1
health:
  config: liveness.yaml
  nodes:
    - current: upcloud:prod
      inventory_alias: node-a
    - current: vultr:standby
      inventory_alias: node-b
rotations:
  - current: upcloud:prod
    new_env: green
    new_zone: zone-a
    green_sops_file: green.secrets.sops.yaml
    migration_plan: migration.json
```

The health configuration uses the schema and exact target binding documented below. Its relative path resolves from the plan directory. Every rotation source must appear once in the health pool; standby nodes may be included without being rotated. Inventory provider/environment and public service identity must agree with that mapping and the liveness target. Keep the plan and its operational inputs private.

`min_active` counts distinct surviving nodes with fresh authenticated success for every required profile. A healthy UDP-only node counts without TCP/443; an open TCP socket, watchdog result, stale report or unknown client path does not count. The current target and already-completed original targets are excluded. Provision enough independent standby capacity for the complete plan; new green nodes are not silently adopted into its survivor pool. The controller rechecks evidence after operator confirmation, immediately before rotation. Normal blue-green plan, deployment and client-pivot reviews still apply.

`make fleet-rotate PLAN=... DRY_RUN=1` (direct script: `--dry-run`) validates and describes the plan without opening its liveness file, contacting hosts or creating progress. `make fleet-rotate PLAN=... RESUME=1` (direct script: `--resume`) accepts only an unchanged complete plan and a valid private journal. Progress remains in `.fleet-state/fleet-rotate-<id>.json` under a per-plan lock. The `.fleet-state` directory must be owner-only (`0700`), and journal/lock files owner-only (`0600`). Review ownership before correcting legacy directory modes; never delete or rewrite a journal to satisfy admission. Successful completed entries are not rerun. Reordered entries, changed health mappings or thresholds, legacy journals, unsafe files and concurrent execution refuse.

The controller checks the maximum survivor count for each step before the first rotation. Both plan modes refuse a shortage. The dry-run output shows the maximum for each step.

Before rotation, make sure the source provider exports `server_instance_sha256` and the generated inventory has the matching `vpn_instance_sha256`. Follow the [provider output update procedure](../how-to/deploy.md#known-good-tag) if either value is missing. The controller checks this binding before provisioning and checks both nodes before migration. A failed check leaves the phase available for review and resume.

After you approve provisioning, configure the green SSH and Tailnet identities. Review the migration that the controller displays. It saves the digest in the private journal before it asks you to enter the digest. Use an empty reply to pause. With `RESUME=1`, the controller uses the existing green node and asks for that migration digest again. Use the same private inputs. After approval it checks the survivor floor again, renders the pair and checks the approved migration against the current inputs. It does not run a second apply.

The controller persists an in-flight marker before starting each external phase of blue-green. If that external step fails, is interrupted or cannot durably record its completion, automatic resume refuses because the infrastructure outcome may be uncertain. A retained private `.pending` file likewise fences uncertain journal publication and preserves the prior complete state; it is not permission to replay a step. Inspect the retained journal and reconcile the exact blue/green resources using the existing deployment and recovery runbooks before preparing a new reviewed plan. Do not delete progress, change its index or treat a successful source check as proof that the external step completed. A normal invocation never overwrites an existing journal.

Old unversioned plans require explicit conversion to this contract. Old progress has no trustworthy plan identity and is not migrated automatically. These source changes do not authorize live status collection, sentinel execution or rotation.

## Configuration

Store the operator configuration at `~/.config/vpn-provision/liveness.yaml` with mode `0600`. Sentinel IDs and policy names must describe technical path signatures, not carriers, operators, or geography.

`probe_url` must be an operator-owned HTTPS origin that runs `scripts/serve-payload-probe.py` behind its reverse proxy; [the payload probe origin](../how-to/payload-origin.md) provides one. Every probe, the direct control included, POSTs an exact `bulk_bytes` body (64 to 256 KiB, default 128 KiB) to `probe_url?bytes=<bulk_bytes>`; the origin answers 200 only after it read that exact body and then returns the same number of bytes. A probe passes only when curl reports `bulk_bytes` downloaded and uploaded. A zero-body URL such as a 204 endpoint is refused: a post-handshake cut lets the TCP and TLS handshake and the first TLS record (about 16 KiB) through and then drops the flow without a reset, so a zero-body answer passes during the cut. The path must be exactly `/__throttle_probe` on the origin host, as the helper accepts no other path. Keep the reverse proxy's request and response buffering on (the nginx defaults): the helper's four-worker cap and ten-second connection deadline then bound only the local leg, while the probe's own timeout covers the filtered path. The direct control and every profile reach the same origin, so only an `ok` or `throttled` control makes profile failures delivery evidence. A `stalled` control can mean a stalled origin, and the result is then `unknown` instead of a fleet-wide rotation candidate. Place the origin on a path that the cut does not affect.

```yaml
schema_version: 2
probe_url: https://payload-origin.example/__throttle_probe
expected_status: 200
bulk_bytes: 131072
probe_timeout_seconds: 15
degraded_after_ms: 3000
stale_after_seconds: 120
evaluation_interval_seconds: 120
failure_threshold: 3
otp_ttl_seconds: 3600
expected_runtime:
  sing_box: 1.14.10
  xray: 26.10.31
  awg: 1.0.0
  awg_toolchain: "<64-character source-input digest from the installed toolchain>"
policies:
  - id: p2-node
    required_profiles: [p2-hysteria2, p2-amneziawg]
    min_failed_vantages: 2
sentinels:
  - id: tls-freeze-a
    ssh_target: sentinel-a
    ssh_transport_host: sentinel-direct
    ssh_host_key_alias: sentinel-a
    policy: p2-node
    vantage: external
    target:
      inventory_alias: vpn-p2-node-a
      public_service_address_sha256: "<sha256 of the canonical public service address>"
      deployable_digest: "<deployable_digest from the post-apply node manifest>"
      applied_at: 1800000000
    awg_target: {provider: vultr, environment: prod, instance: awg0}
  - id: udp-filtered-b
    ssh_target: sentinel-b
    policy: p2-node
    vantage: filtered
    target:
      inventory_alias: vpn-p2-node-a
      public_service_address_sha256: "<same canonical public service address digest>"
      deployable_digest: "<same post-apply deployable_digest>"
      applied_at: 1800000000
    awg_target: {provider: vultr, environment: prod, instance: awg0}
```

The contract is `contract/protocol-liveness.schema.json`. Replace the toolchain placeholder with the actual installed source-input digest. Each sentinel also binds one exact post-apply node: the canonical inventory alias, SHA-256 of the canonical public service address UTF-8 bytes without a newline, the deployed node manifest's `deployable_digest`, and the publication epoch for that exact liveness target binding. Generate these values from the same immutable exact-node selection used by deployment; do not copy a listener address or timestamp from an earlier run. Every emitted profile variant in that sentinel's policy must use the same canonical public service address and match its digest; a multi-node aggregate must be split into separate exact-node policies. A policy without the runtime pins required by its assigned profiles, explicit AWG provider/environment/instance when AWG is required, or a vantage is rejected; it does not fall back to an older installation format. Each `ssh_target` is an operator-controlled OpenSSH alias with an existing host-key pin. Optional paired `ssh_transport_host` and `ssh_host_key_alias` preserve that identity on a direct transport. Active sentinel commands disable proxy commands, multiplexing, forwarding, local commands and password authentication, but still read the operator's alias configuration. This differs from passive `inspect` isolation. There is no public result collector.

## Sentinel onboarding

Create a unique client with `scripts/new-client.sh` for each sentinel. Do not reuse UUIDs, short IDs, Hysteria passwords or AWG keys between sentinels. The client registry must mark it issued, delivered or active. Install pinned sing-box and Xray, plus ip, curl and Python through the sentinel's trusted image workflow. AWG uses the immutable source-built toolchain managed by `scripts/install-awg-client-tools.py`; the sentinel verifies its canonical manifest, tree and binary hashes beneath `/opt/ripdpi-real-vps-awg-nat/toolchains/<source-input-digest>`. A PATH binary or matching version banner alone is insufficient. Toolchain installation is a separate authorized action; onboarding does not download or install runtimes.

From a clean committed checkout, explicitly supply the target mapping, for example `make install-liveness-sentinel HOSTS=vultr:prod COHORTS=device-full LIVENESS_CONFIG=~/.config/vpn-provision/liveness.yaml SENTINEL=tls-freeze-a CLIENT=liveness-a`. Supply the one-time AWG private key on stdin. Interactive input is prompted only after terminal echo is disabled; a pipe or redirected private file needs no prompt. Terminal settings are restored after a read error or Ctrl-C, and unavailable echo control refuses input. Onboarding decrypts once into a private temporary directory, invokes only the canonical client formats required by the selected profiles, matches the supplied key to the selected peer, and validates generated profiles with real local parsers before any remote writes. REALITY and XHTTP use Xray; Hysteria2 uses sing-box. Xray supplies the hybrid REALITY ClientHello required by the current server. Existing P0 sentinels must regenerate their profiles; P0 configurations assigned to sing-box are refused. XHTTP retains verified TLS. No full secrets document, server private key or another client's credentials reach the sentinel.

### Prepare a cloud sentinel's runtime with the `liveness-sentinel` role

A permanent cloud sentinel gets its probe engines from the Ansible role `liveness-sentinel`, enabled by `vpn.enable_liveness_sentinel` (research tier; the host needs `allow_research_roles: [liveness-sentinel]`, as in `vpn-split-hop-egress-live.yml`). The role installs the pinned sing-box and Xray into `/opt/ripdpi-liveness-sentinel/bin` after digest and version checks, never touching `/usr/local/bin/xray`, and builds the AWG toolchain under `/opt/ripdpi-real-vps-awg-nat/toolchains/<digest>` with `scripts/install-awg-client-tools.py`. It starts no service and opens no listener. Engine versions and digests come from `ansible/roles/liveness-sentinel/files/runtime-pins.json`, which the disposable executor flow reads too. The AWG source bundles, vendor archive and digests are private controller-side extra vars (`liveness_sentinel_awg_*`, built with `scripts/build-awg-source-bundle.sh`). The native probe uses only the role prefix when that directory exists, so a missing engine fails the `expected_runtime` comparison; sentinels without it keep PATH lookup. After converge, fetch the pins and copy them into the liveness configuration's `expected_runtime`:

```sh
ansible <node> -b -m ansible.builtin.fetch -a 'src=/opt/ripdpi-liveness-sentinel/expected-runtime.json dest=<private-dir>/expected-runtime.json flat=yes'
```

The file holds `awg`, `awg_toolchain`, `sing_box` and `xray`. The role runs only through an authorized deploy of that node.

When an engine pin changes, an installed sentinel that uses this engine reports `runtime_mismatch` for all its profiles after the deploy. Do these steps in this order:

1. Put the new pinned engine on the `PATH` of the operator machine.
2. Deploy the sentinel node.
3. Copy the new values into `expected_runtime`.
4. Run `make install-liveness-sentinel` again for each sentinel that uses the engine. Only `p2-hysteria2` uses sing-box.

### Disposable consumer-uplink executor

The retired Raspberry Pi is replaced for one-shot acceptance by an exact, non-default Colima profile. `prepare-disposable-liveness` starts it only through the machine build gate with `autoActivate=false`, no host mounts, no reachable VM address, no port forwarder, and no generated SSH config. The controller requires PID 1 to be systemd, passwordless local sudo, an unchanged Docker context, a private mode-0600 Colima config, and a root-owned executor UUID marker. It writes an owner-private manifest with a maximum six-hour lifetime; failure before that manifest exists stops and deletes the exact profile.

Use the Makefile as the only operator surface for this lifecycle. Keep every path in an owner-private directory and pass the AWG key on standard input rather than as a Make or process argument:

```sh
make prepare-disposable-liveness \
  EXECUTOR_PROFILE=vpn-liveness-<run-id> \
  EXECUTOR_MANIFEST=<private-dir>/executor.json

make install-disposable-liveness-sentinel \
  HOSTS=upcloud:ci-staging-<run-id> COHORTS=device-full-staging \
  LIVENESS_CONFIG=<private-dir>/liveness.yaml \
  SENTINEL=<sentinel-id> CLIENT=<dedicated-client-id> \
  EXECUTOR_MANIFEST=<private-dir>/executor.json \
  EXECUTOR_BINDING=<private-dir>/binding.json \
  STAGING_CLEANUP_MANIFEST=<private-dir>/staging-cleanup.json \
  < <private-dir>/awg-private-key

make protocol-liveness-disposable \
  LIVENESS_CONFIG=<private-dir>/liveness.yaml \
  EXECUTOR_MANIFEST=<private-dir>/executor.json \
  EXECUTOR_BINDING=<private-dir>/binding.json

make deonboard-disposable-liveness \
  EXECUTOR_MANIFEST=<private-dir>/executor.json \
  EXECUTOR_BINDING=<private-dir>/binding.json \
  STAGING_POST_DESTROY_EVIDENCE=<private-dir>/staging-destroy.json \
  LIVENESS_SENTINEL_REGISTRY=<private-dir>/sentinels.json \
  LIVENESS_CONFIG=<private-dir>/liveness.yaml \
  SOPS_FILE=<encrypted-secrets-file> \
  DEONBOARD_EVIDENCE=<private-dir>/deonboard.json
```

Each invocation accepts exactly one lifecycle goal. The Make boundary rejects extra command-line variables, Make or shell expansion syntax, and quote-bearing values before recipes or eager source-identity expressions can evaluate them. Only the install goal accepts and exports the exact `HOSTS`/`COHORTS` mapping; the existing installer validates provider/environment pairs and cohort names. Supply its dedicated encrypted `SOPS_FILE` and age-key path through the scoped process environment. Do not use a production secrets file for staging.

`install-disposable-liveness-sentinel` requires that executor manifest, the UUID-bound staging cleanup manifest, and a new private binding path. Preflight runs before AWG key input or decryption. The installer then binds the executor UUID and manifest digest to the exact liveness configuration, sentinel, dedicated client, generation, source/runner/public-profile provenance, target identity and cleanup-manifest digest before the first remote write. All install and report commands use `colima ssh --profile <exact-profile>`; the configured ordinary SSH alias is not an alternate route for this execution.

`protocol-liveness-disposable` revalidates the live profile and private binding, then accepts the report only when its generation, provenance and target identity match that binding byte-for-byte. The public report schema stays unchanged; the redacted aggregate adds only executor kind, executor-identity digest and manifest digest from the private cross-link. This proves one consumer-uplink observation, not a second physical vantage, recurring uptime, filtered-path quorum, or Android behavior.

Finally, `deonboard-disposable-liveness` requires the exact mode-0600 guarded destroy evidence whose manifest digest is already bound and whose provider result is `verified` (or a pre-expiry apply finalized after expiry), with server and root storage absent and no active owned resources. It removes the dedicated client from every Xray, Hysteria, AWG, Snell and client-registry collection in an encrypted sibling first, then removes the exact local assignment and dedicated single-sentinel config, and only then stops/deletes the root-marker-bound profile. Every step is retryable; partial or foreign identities refuse without deleting them. The private manifest, binding, provider-absence evidence and categorical de-onboarding receipt remain as the audit boundary.

When bootstrap fails before onboarding, do not synthesize a binding to use normal de-onboarding. First run `make retire-unbound-staging-client` with `UNBOUND_STAGING_INTENT`, `STAGING_CLEANUP_MANIFEST`, `STAGING_POST_DESTROY_EVIDENCE`, `SOPS_FILE`, `UNBOUND_CLIENT_JOURNAL` and `UNBOUND_CLIENT_RECEIPT`. The retained registered manifest binds pre-destroy state; the verified reserved absence and the empty state pulled from the encrypted backend authorize this separate encrypted transaction. The new state digest is frozen through publication. Copied authority refuses. The one onboarding output shape it accepts is a refused finalization's prefix of the authority epoch, then the liveness config, then the executor manifest copy, for example after `onboarding-refused`: the authority must have its exact three fields, the liveness config must equal the intent's liveness with that epoch, and the manifest copy must equal the original executor manifest bytes. A binding, registry, pending registry, promotion config, a profile assignment record, a gap in that order or any other content refuses with `retirement-bound`. Their digests join the journaled request, so keep these outputs in place, unmodified, until both retirements finish; a changed output refuses resume with `retirement-bound`, and removing only the last one refuses with `retirement-journal`. Old unregistered retirement journals cannot resume under this authority contract.

Then run `make retire-unbound-staging-executor` with the same seven inputs and a fresh `UNBOUND_EXECUTOR_RECEIPT`. It requires the verified client journal, matching final ciphertext and semantic client absence, then verifies the original prepared manifest's VM marker/configuration and Docker context. The first removal requires that VM running so its marker can be checked; an interrupted removal can resume after stop or delete. Expiry permits cleanup. A private profile journal serializes prepare, binding and removal, refuses assigned executors, and fences retired profile names from reuse. Retain these one-shot names and all evidence; use a new profile for a new run. Success requires both directory and `colima list` absence and never changes the default Docker context. Age credentials remain inherited environment values; these targets never contact providers or deployed hosts.

A prepared executor can be left without that path: no intent names it, or its run's client was already retired, so no client receipt can exist. After its manifest has expired, run `make retire-expired-disposable-liveness EXECUTOR_MANIFEST=… EXECUTOR_RECEIPT=…` with a fresh receipt path. Expiry is the authority: binding requires a live manifest, so an expired executor can never be assigned again. The command uses the same profile journal and removal steps as `retire-unbound-staging-executor`. It refuses before the expiry time (`executor-not-expired`) and refuses an executor that was ever assigned (`executor-claimed`); an assigned executor leaves only through `deonboard-disposable-liveness`. The receipt has the status `retired-expired` and no client field, and the command appends a best-effort audit record. Resume an interrupted removal with the same command and receipt path: `executor-claimed` also refuses a removal that the other retirement command started. Like the unbound path, the first removal requires the VM running so its marker can be checked.

Installation stages a complete private generation, then starts a bounded detached systemd job. A shared lock serializes install and probe. Pending state snapshots the previous launcher, engine, sudo rule and current generation before activation. A failed initial authenticated probe restores that state. A committed receipt bound to the exact generation, runner and public profile is required before the controller publishes its assignment. New candidates and active probes require the current runtime contract. Before an upgrade, the engine authenticates the previous generation's exact files against its private receipt, without parsing that generation under new runtime rules. It preserves all file, identity and digest checks. New P0 candidates still require Xray. Lost SSH leaves public pending metadata; retry first reconciles the same generation's receipt. Queueing a job is not success. The probe deadline is the per-request timeout multiplied by the control plus logical profile count, with 240 seconds for bounded setup and cleanup (315 seconds for default fullstack, at most 540). SSH collection adds a 20-second transport margin. The job and monitor have a 600-second limit; receipt reconciliation has 660 seconds. Runtime files are sealed root-owned (directories/executable runner 0500, configuration 0400). The sudo rule permits only the fixed no-argument launcher.

The AWG adapter creates the userspace interface in the host namespace, moves only that interface into a temporary network namespace, and adds both host addresses, the shared MTU and both default routes inside the namespace. The userspace UDP socket retains the sentinel's normal underlay while the host routing table remains unchanged. A successful AWG verdict requires in-namespace DNS resolution, a fresh handshake and the expected IPv4 and IPv6 HTTPS responses on port 443. Both probes run in parallel within one deadline; reports retain each family result, and either family failing prevents a positive AWG verdict. The probe URL must be a dual-stack hostname. A policy with `awg_ipv6: ipv4-only` (the default is `dualstack`) is for hosts that refuse device IPv6 by design, such as a split-hop Node A in family scope. The sentinel installer copies the policy into each generation's metadata, so the on-node initial probe that commits a new generation accepts the same IPv6 refusal; a generation without the field is treated as `dualstack`. There, the AWG verdict follows the IPv4 result when the IPv6 probe fails only with `policy_refused`: curl reports `Permission denied` for every IPv6 address, which is the ICMPv6 administratively-prohibited reply that the server returns through the live tunnel. An IPv6 timeout, reset or other failure stays a failure under both modes, and the runner always reports the refusal as an honest `blocked` profile that only the policy can accept. The namespace, interface, and userspace process are removed on success, failure, timeout, or signal. Existing interfaces are never adopted or removed. All curl calls disable curlrc and ambient proxies; SOCKS calls also override NO_PROXY bypass.

`make liveness-profile-check` exercises both canonical emitters and the real pinned sing-box/Xray parsers. It is mandatory in `make ci-fast` and hosted CI. Loopback and parser tests do not establish external four-protocol acceptance. Reports separate controller revision, runner hash, client generation, public profile digest, runtime versions and declared vantage. Schema two also carries the exact inventory alias, public-service-address digest, deployed manifest digest, binding-publication epoch and required profile set. The installer cross-links those fields to the exact source, runner and public profile before publishing its receipt. A positive logical profile includes DNS through that profile and an authenticated HTTPS response; AWG additionally requires a fresh handshake. The controller revision is still not a server revision by itself. This evidence does not prove UDP application payload, IPv6, Android, filtered-path quorum, rotation or offsite restore.

### Disposable staging run limits

These limits come from one complete split-hop staging rollout. Plan for them before you prepare the executor:

- **One executor window for the whole rollout.** The manifest lifetime is at most six hours, and a binding never moves to a new executor. Every deploy that runs the promotion proof (first onboarding, each later cohort converge, and the acceptance probe) must finish in that window. A serial split-hop rollout (first deploy, ingress, family, acceptance) took about 2.5 hours, and each deploy with its dry-run took 30 to 40 minutes. When the window expires, run the guarded destroy, de-onboard the node and start a fresh cycle with a new executor.
- **De-onboarding after a manifest reissue.** When `staging-cleanup-reissue` replaced the manifest after onboarding (for example, a provider firewall listener change), pass the manifest that the binding names as `BOUND_CLEANUP_MANIFEST` and the reissued manifest as `REISSUED_CLEANUP_MANIFEST` in the environment. The Make boundary refuses them as command-line variables, and without them de-onboarding refuses with `deonboard-binding`.
- **Pending installation recovery.** When the installer reports `installation-unknown-pending-preserved`, the detached job failed. The installer can wait about 11 minutes before it reports this, and the job journal shows only the exit status. Run the job's `engine.py install <job-id>` as root in the executor to see its output. If the job then commits, run the same install command again: it reconciles the committed receipt and publishes the assignment.
- **Operator path quality.** The proof runs the probe once. UDP profiles (Hysteria2 and AmneziaWG) fail as `blocked` or `throttled` when the executor's path through the operator uplink has high jitter: with about 60 ms round-trip deviation, half of the runs failed, and with about 6 ms all passed. Measure the path before you start a cycle, and do not weaken the proof to pass a bad path.
- **Tailnet exit-node path.** When the executor leaves through an operator Tailscale exit node, QUIC profiles need a tunnel MTU of 1420; the 1280 default blocked Hysteria2. An exit node does not forward client traffic to its own local subnet, so the staging nodes must have public addresses outside that subnet (use another provider zone if necessary).

## Decision and promotion behavior

Run `make protocol-liveness LIVENESS_CONFIG=~/.config/vpn-provision/liveness.yaml` to inspect one redacted evaluation. `ok` and `throttled` prove the profile moved the bulk body in both directions through authenticated data-plane traffic. Three verdicts report a delivery failure and contribute to rotation only when the direct control succeeds: `stalled` (curl timed out after bytes moved: `stall_direction` is `download` when any response arrived, since the origin answers only after the whole upload, and `upload` when only request bytes left; `bulk_bytes_received` and `bulk_bytes_sent` record the counts), `reset` (the flow was torn down by a reset or an early close, curl exit 16, 18, 35, 52, 55, 56 or 92) and `blocked` (nothing moved before the timeout, the connect failed, or the local SOCKS client could not connect, curl exit 7 or 97). `unknown` and `error` inhibit rotation. Through the local SOCKS client curl counts bytes that the client accepted, so an upload stall marks the direction without proving where on the path the upload stopped.

For SSH transaction confirmation, materialize a separate same-owner `0600` JSON file and invoke the fixed proof directly:

```json
{
  "schema_version": 1,
  "liveness_config": "/absolute/owner-private/liveness.yaml",
  "expected_sentinels": ["tls-freeze-a", "udp-filtered-b"],
  "target_identity": {
    "inventory_alias": "vpn-p2-node-a",
    "public_service_address_sha256": "<64 lowercase hex>",
    "deployable_digest": "<64 lowercase hex>",
    "applied_at": 1800000000,
    "required_profiles": ["p2-amneziawg", "p2-hysteria2"],
    "source_revision": "<40 lowercase hex>",
    "runner_sha256": "<64 lowercase hex>",
    "public_profile_digest": "<64 lowercase hex>"
  }
}
```

Before any readiness SSH or site convergence, the deployment controller splits its private alias mapping and runs `scripts/sshd-promotion-proof.py --validate-config --config <per-node-file>` for every selected alias. This read-only mode validates the complete liveness schema and semantics plus the exact sentinel, target and required-profile cross-links. It exits silently with `0` or emits only the categorical `configuration-refused` error with `2`; it does not probe, create state or publish a receipt. Every selected config must pass before the first node is contacted.

`scripts/sshd-promotion-proof.py --config <file>` synchronously runs only the fixed evaluator and returns only `inventory_alias`, the public-service-address digest, the deployable digest and the earliest accepted observation epoch. It accepts an exact sentinel set only when the aggregate is healthy, every required profile is exactly `ok`, all observations are at or after `applied_at`, DNS and authenticated handshake proofs are true, and AWG has a fresh handshake. `throttled`, stale, missing, extra, wrong-target or wrong-source evidence refuses categorically. The tool uses the stricter of the liveness freshness policy and a five-minute promotion ceiling. It does not print raw addresses, child output or credentials. Loopback smoke, service status and a current SSH session are not promotion proof. A caller must still establish a fresh pinned non-multiplexed SSH session and the remaining guest/provider rollback checks before remote confirmation. In particular, `applied_at` is the liveness binding publication time, not the current SSH transaction time; the controller must separately require the returned `observed_at` to be at or after that node's current SSH apply completion. For a serial multi-node deployment, the controller owns one private `0600` exact-alias-to-singular-config mapping and invokes this singular proof for each selected node; the operator does not run a separate deployment command per node.

### Nodes that publish no client listener

A split-hop egress Node B has no data plane that a sentinel can probe. Its `DEPLOY_PROMOTION_CONFIG_FILE` entry is the schema-1 document `{"schema_version": 1, "kind": "no-public-listener", "target_identity": {...}}`, where `target_identity` holds exactly the alias, public-address digest and deployable digest. The deployment controller admits it only when the host's own inventory row records `terraform_public_listeners_b64` as the empty list, no `[vpn:vars]` line, operator override or deployed secret sets that variable, and the host's effective `vpn` sets `enable_split_hop_egress: true` and each of `enable_xray_reality`, `enable_nginx_xhttp`, `enable_hysteria` and `enable_amneziawg` explicitly to `false` (`site.yml` treats an absent Hysteria or AmneziaWG toggle as on). Any other host refuses before the first SSH contact. The proof validator does not run for this kind, and the SSH baseline transaction runs no sentinel proof: the fresh pinned status RPC and SFTP session on every management transport after apply are the whole promotion evidence. The runtime listener preflight still requires the empty runtime listener manifest to match the provider contract.

### First onboarding during a disposable staging deployment

For exactly one `upcloud:ci-staging-*` host in `device-full-staging` or `device-full-warp-staging`, the `DEPLOY_PROMOTION_CONFIG_FILE` alias mapping may contain a schema-1 `kind: disposable-staging-intent` instead of an already-installed proof config. Its exact fields are `schema_version`, `kind`, `target_identity`, `host`, `cohort`, `client`, `liveness`, `inputs` and `outputs`. `target_identity` contains only the selected alias, public-address digest and deployable digest. `cohort` names one of those two four-profile cohorts and must equal the host's single inventory cohort. `liveness` uses the normal schema-2 policy with exactly one sentinel, one policy requiring all four profiles, the matching UpCloud AWG target, and **no `applied_at`**. There is no caller-provided binding timestamp or command/hook field.

The supported entry point is `make deploy` with this intent as the selected alias's value in the private `DEPLOY_PROMOTION_CONFIG_FILE`. Prepare the intent with the local `make prepare-disposable-promotion-intent` command, which reuses the exact [validator](../../scripts/disposable_promotion.py) and [liveness schema](../../contract/protocol-liveness.schema.json): one dedicated client already present in the selected encrypted staging secrets, one all-four-profile policy/sentinel, exact inventory/source/address identity, the current registered cleanup manifest and an executor manifest from `make prepare-disposable-liveness`. The normal `dry-run` checks deployment contexts but does not validate or execute onboarding capabilities; `deploy` validates and snapshots the intent before host writes. Do not substitute an already-installed promotion config on the first run.

Before preparing the intent, install the sentinel runtimes into that executor with `make provision-disposable-liveness-runtime EXECUTOR_MANIFEST=… RUNTIME_WORK_DIR=…`, where the work directory is an existing empty mode-0700 directory. It verifies the live executor manifest, installs the executor packages plus `golang-1.24-go`, installs sing-box and Xray for the executor architecture from release archives pinned by version and SHA-256 in `ansible/roles/liveness-sentinel/files/runtime-pins.json`, and builds the AWG toolchain offline with `install-awg-client-tools.py` from bundles of the pinned `amneziawg-go`/`amneziawg-tools` commits and a `vendor/` archive made on the operator machine. It prints the `expected_runtime` block for the predeployment liveness configuration; the operator machine's local sing-box and Xray must report the same versions. It reads no client credentials. A staging node whose generated secrets carry a self-signed certificate needs that certificate as an explicit trust anchor, because the liveness profiles require verified TLS and refuse `insecure`: extract only the public certificate (`sops --decrypt --extract '["nginx_xhttp"]["cert_pem"]'`) into a private file and pass it as `STAGING_TRUST_ANCHOR=<file>`. The staging generator writes the same certificate to `hysteria.cert_pem`, so this one anchor covers `p1-xhttp` and `p2-hysteria2`. The liveness Xray profile sets `useSystemCA: true`, because Xray otherwise verifies against its built-in CA list and ignores the system store. The command refuses, before it contacts the executor, a file that is not exactly one PEM certificate, that is not self-signed, that is outside its validity period or whose subject alternative names are not exactly one non-wildcard DNS name. It adds `ca-certificates` to the executor packages, installs an accepted anchor as `/usr/local/share/ca-certificates/ripdpi-staging-anchor.crt`, runs `update-ca-certificates` and adds `trust_anchor_sha256` to its output. This is the same trust that `scripts/ci-real-deploy.py` gives its disposable runner; the anchor ends with the executor at de-onboarding. `make prepare-disposable-liveness` starts Colima under umask 077 because the executor contract requires an owner-only profile configuration.

The preparer accepts a private **JSON** predeployment liveness configuration (the schema-2 document above, without `applied_at`) and explicit path references. Use canonical absolute paths, a mode-0600 configuration under a mode-0700 directory, and an existing empty mode-0700 output directory. Symlinked or insecure ancestry and nonempty destinations refuse. Export only the selected run's inputs, then invoke one goal without command-line assignments:

```bash
export PROMOTION_LIVENESS_CONFIG=/absolute/private/predeployment.json
export PROMOTION_CLIENT=staging-client
export PROMOTION_COHORT=device-full-staging
export PROMOTION_SOPS_FILE=/absolute/private/staging.enc.yaml
export PROMOTION_AGE_KEY_FILE=/absolute/private/age-key.txt
export PROMOTION_AWG_KEY_FILE=/absolute/private/awg-key.txt
export PROMOTION_EXECUTOR_MANIFEST=/absolute/private/prepared-executor.json
export PROMOTION_CLEANUP_MANIFEST=/absolute/private/cleanup-manifest.json
export PROMOTION_OUTPUT_DIR=/absolute/private/new-intent
env -u MAKEFILES -u MAKEFLAGS -u GNUMAKEFLAGS -u MFLAGS \
  mise exec -- make prepare-disposable-promotion-intent
```

Create the selected empty output directory with mode 0700 before invoking the helper; it never creates directories or changes their permissions. Success publishes only private `intent.json` and `deployment-inputs.json`; use the latter as `DEPLOY_PROMOTION_CONFIG_FILE`. The command reads the configuration, leaves credential files unopened and performs no network or enrollment action. It derives the host from the configured AWG target, takes the cohort from `PROMOTION_COHORT` and validates the supported staging policy; it does not verify current provider identity, source parity or readiness, and creates no epoch or acceptance receipt. Those checks remain in deployment. A publication failure retains a private partial directory and returns failure. Inspect that exact directory before removing or replacing local drafts; retained partial files are never silently reused or overwritten.

`inputs` names absolute private paths for `sops_file`, `age_key_file`, `awg_key_file`, `executor_manifest` and `cleanup_manifest`. The deploy controller snapshots these before readiness or host writes, checks the exact cleanup UUID/state/hostname/address binding and executor manifest lifetime, decrypts through the canonical SOPS script, and compares that plaintext with the deployed secret document and the enrolled client's AWG key. No key bytes cross Ansible's stdin JSON, process arguments or environment. Check mode neither reads these capabilities nor performs onboarding.

`outputs` names distinct absolute files in persistent owner-only directories: `authority`, `liveness_config`, `executor_manifest`, `registry`, `binding` and `promotion_config`. Do not place them under the deploy controller's temporary directory. Keep them with the UUID cleanup artifacts until guarded de-onboarding; the encrypted input file and age key remain private capabilities, not outputs. The fixed baseline adapter installs the disposable sentinel **after data-plane roles and before the first SSH prepare RPC**. It publishes the actual binding epoch, invokes the canonical installer with the scoped key on stdin, and requires a fresh four-profile proof even when SSH policy is unchanged. Changed SSH policy still requires a separate fresh post-apply proof before confirmation.

A retry preserves the epoch and reuses only an exact committed assignment, executor binding and remote generation receipt; it does not install a new generation over a completed binding. Interrupted local publication can resume from the private authority document. Foreign/conflicting outputs, unknown remote state, a changed source/ciphertext or an expired cleanup/executor deadline refuse without overwriting evidence. A binding-only interruption that cannot be reconciled by the canonical installer's pending registry requires manual recovery; never delete the binding to make the next run proceed. A failure to remove controller-owned plaintext aborts categorically; a retained private file is a cleanup residual, not a claim of successful erasure. These controller tests do not replace actual disposable-executor, protocol or provider acceptance.

For monitoring without a warm spare, run `make monitor-protocol-liveness LIVENESS_CONFIG=~/.config/vpn-provision/liveness.yaml`. It stores the latest redacted evidence beneath `${XDG_STATE_HOME:-~/.local/state}/vpn-deploy/protocol-liveness`, sends ntfy alerts on unhealthy transitions and recovery to the service that `NTFY_URL` names, using `watchdog_secrets`, retries failed delivery, and emits at most one reminder per day while the state is unchanged. Evaluator startup, timeout, and output failures become persisted `unknown` evidence and alerts instead of silently leaving stale state. Notification credentials normally come from an owner-controlled `0600` materialized secrets file; unattended runs materialize it through `decrypt-secrets.sh` and remove it immediately. Explicit `NTFY_TOPIC`/`NTFY_TOKEN` environment overrides are supported for isolated testing and operator-controlled one-shot runs.

A sentinel fails its policy only when every required logical profile is `stalled`, `reset` or `blocked`. A logical profile with multiple endpoint variants remains alive when any variant succeeds; variants are executed concurrently within one bounded probe stage, and redacted per-variant verdicts remain in the evidence. A policy becomes `rotation_candidate` only when `min_failed_vantages` sentinels fail. Three consecutive two-minute candidate evaluations issue the existing OTP; no command promotes automatically.

`make promote-spare PROVIDER=… BLUE_ENV=… GREEN_ENV=… OTP=… LIVENESS_CONFIG=…` (the watcher prints the first four) reruns the probes before consuming the OTP. It also requires `ANSIBLE_SSH_PRIVATE_KEY_FILE`, `GREEN_SOPS_FILE` and `DEVICE_MIGRATION_PLAN`, the inputs that [blue-green](../how-to/rollback.md) refuses without. When one of them is unset, promotion stops and the OTP stays pending. Promotion is refused if liveness recovered, evidence became indeterminate, the candidate policy changed, the configuration hash changed, or provider/environment binding changed. Blue-green verification and the existing operator traffic-pivot confirmation remain mandatory. While a promotion runs, each watcher run logs `promotion in progress` and exits 0 without probes or alerts; checks resume after `promote-spare` exits.

Add `LIVENESS_CONFIG = $(HOME)/.config/vpn-provision/liveness.yaml` to the complete private fleet Make configuration. Preview and install it with `make install-operator-crons DRY_RUN=1 && make install-operator-crons`. Set `NTFY_URL` in the same configuration: without it, the installer warns and the scheduled monitors record alerts but cannot deliver them. Without `WARM_SPARE_ENV`, it runs the standalone monitor every two minutes. With `WARM_SPARE_ENV=spare`, the warm-spare watcher owns the same probe cycle and retains the OTP-gated promotion flow. With `WARM_SPARE_ENV` set and `LIVENESS_CONFIG` omitted, the installer refuses unless `MONITOR_STATE_IDENTITY_SOPS_FILE` and `STATE_PASSPHRASE_SOPS_FILE` are set. With these two files, it prints a warning and uses the legacy TCP-only watcher; that compatibility mode cannot detect targeted protocol blocking.

## Staging acceptance

For baseline staging acceptance, prove `p0-reality`, `p1-xhttp`, `p2-hysteria2` and `p2-amneziawg` all return `ok` on that exact staging target and current source/runtime identity, with authenticated traffic and tunnel DNS and a fresh AWG handshake. Fleet acceptance separately probes those profiles on their assigned P0/P1/P2 nodes. `throttled` does not satisfy deployment promotion. The supported one-shot disposable executor supplies one consumer-uplink observation; it does not require two sentinels and does not prove a second physical vantage or Android behavior. Follow [acceptance scope and completion](../how-to/deploy.md#acceptance-scope-and-completion) and retain guarded destroy/de-onboarding evidence.

When monitoring/quorum/promotion behavior is in scope, use at least two sentinels and staging-only endpoint overrides to verify that one blocked profile produces `degraded`, one fully blocked sentinel remains below quorum, quorum failure for three evaluations issues one OTP without promotion, and restoring any required profile invalidates that OTP. These are additional fault-injection tests, not a prerequisite for every ordinary acceptance run. Never change production routes or firewall rules to simulate them.

### Partial endpoint availability

Every emitted XHTTP endpoint is observed separately. A usable alternate retains the profile's positive delivery result, while any non-ok endpoint variant makes the aggregate operator decision `degraded`. The evidence retains each variant's actual verdict; partial availability alone does not create a rotation candidate. The public profile digest includes the admitted XHTTP mode and XMUX limits, so a previous tuning profile cannot be credited to a newly selected one.

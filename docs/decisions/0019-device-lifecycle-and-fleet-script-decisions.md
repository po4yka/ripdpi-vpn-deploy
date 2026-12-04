# 0019 — Device lifecycle, migration and fleet script decisions

> **Status:** Current · **Type:** decision · **Tier:** —

Status: Accepted — 2026-12-04

## Context

The `scripts/` tree holds the device lifecycle controller and its remote probe worker, the device migration controller, the disposable liveness executor and promotion controller, the fleet inspection, maintenance and rotation controllers, and several small operator tools (`diff-secrets.sh`, `doh-lookup.py`, `emit-qr.sh`, `drift-since-tag.sh`, `docs-reference.py`, `field-analytics-evidence.py`). The decisions below were previously recorded only as source comments. The comment ban removed those comments. This record keeps the decisions that no other document holds. Decisions that are already written down stay where they are: [the scripts design notes](../../scripts/DESIGN-NOTES.md), [device lifecycle](../how-to/device-lifecycle.md), [device migration](../how-to/device-migration.md), [protocol liveness](../reference/protocol-liveness.md) and [deploy](../how-to/deploy.md).

## Decision

### Device lifecycle

#### Completion re-verifies runtime and probes again after publication

After grant publication, every completion, including a resumed one, verifies the canonical runtime of every affected host again with `verify_only=True`, and then probes the native credentials again, although runtime adoption already probed them. Journal progress is not proof that the runtime still matches, and a session that a node accepted before publication is never evidence of the new state.

Applies to: `scripts/device_lifecycle.py`

#### Each Snell variant gets its own userkey

Issuance generates a fresh userkey for the device in every selected Snell variant. Variant credentials stay distinct even on one device, so one variant can be revoked without the others.

Applies to: `scripts/device_lifecycle_credentials.py`

#### Cohort matching ignores `observability-control`

When the controller compares a host's inventory cohorts with the manifest cohort, it removes the `observability-control` membership first. That group is a monitoring role membership, not a transport cohort.

Applies to: `scripts/device_lifecycle_io.py`

#### Runtime adoption gives the certificate check explicit variable files

Runtime adoption sets `VPN_CERT_VARS_FILES` to the ordered all, vpn and cohort group variables, the host metadata, the secrets file and any extra variables file. The certificate check cannot resolve the frozen inventory's connection context by itself.

Applies to: `scripts/device_lifecycle_io.py`

#### Private probe material never enters argv

The remote probe worker source and its private request travel base64-embedded in a program on SSH stdin. The worker captures bounded command output in private temporary files and never copies it into the result or a command argument. Naive Basic credentials reach curl as a quoted `proxy-user` line in a configuration read from stdin: control characters are refused and backslashes and quotes are escaped. Process listings expose argv, command output can contain credentials or profile data, and the quoting prevents newline and option injection.

Applies to: `scripts/device_lifecycle_io.py`, `scripts/device_lifecycle_probe_worker.py`

#### XHTTP probing requires an XHTTP frontend

For retained-profile probing, XHTTP counts as enabled only when the device's Xray client is present and the cohort sets `enable_nginx_xhttp` or the cohort defaults or the secrets document give an `nginx_xhttp` `server_name`. A retained Xray UUID does not mean that a P0-only node has an XHTTP endpoint.

Applies to: `scripts/device_lifecycle_probe.py`

#### Cleanup commands have their own time budget

Worker cleanup commands clear the traffic deadline and run with their own 5-second timeout. Exhausted traffic time must never prevent cleanup.

Applies to: `scripts/device_lifecycle_probe_worker.py`

#### The AWG runtime token hashes the sorted peer list

The AWG runtime witness token is the SHA-256 of the sorted peer lines. amneziawg-go lists peers in random order, so an unsorted hash would differ between identical states.

Applies to: `scripts/device_lifecycle_probe_worker.py`

#### The Hysteria auth block is parsed strictly

The worker reads the Hysteria `auth:` block line by line and requires exactly `type: userpass`, `userpass:` and JSON-quoted scalar entries; anything else refuses. The canonical template emits exactly this shape, and an empty user map must never be inferred from a parser error or a missing block.

Applies to: `scripts/device_lifecycle_probe_worker.py`

#### The Naive witness requires the server tree

The worker refuses a Naive runtime configuration whose `apps.http.servers` is not a mapping, even when no `forward_proxy` handler remains. The role removes the handler of the last user, so an absent handler is a valid empty state, but a missing server tree is an invalid configuration and must not count as an absent credential.

Applies to: `scripts/device_lifecycle_probe_worker.py`

#### Xray receives the private CA explicitly

When the caller supplies a CA file, the worker adds it to every Xray TLS outbound as a `verify` certificate. Xray verifies against its bundled roots, not the system store, so `SSL_CERT_FILE` alone does not reach it.

Applies to: `scripts/device_lifecycle_probe_worker.py`

#### The AWG namespace move records its intent first

The worker sets the interface location to `uncertain` before `ip link set netns` and to `namespace` after it. Cleanup then reconciles both namespaces when the move fails midway.

Applies to: `scripts/device_lifecycle_probe_worker.py`

#### curl exit 60 proves Naive retirement

For a retired Naive profile with absent identity and confirmed inactive runtime, curl exit 60 counts as denied access. A disabled Naive shares TCP/443 with REALITY, whose certificate does not name the Naive host, so certificate verification fails.

Applies to: `scripts/device_lifecycle_probe_worker.py`

#### Publisher discovery parameters are not remote input

The paths, units and `systemctl` binary of the privileged publisher discovery worker are internal defaults and test seams. The worker never reads them from remote stdin, so remote input cannot choose which binary or units the privileged discovery runs.

Applies to: `scripts/device_lifecycle_publishers.py`

### Process groups

#### Owned process groups are always reclaimed

A controller that starts a command in its own process group signals the group, not only the leader. Publisher discovery sends `SIGKILL` to the group in `finally` on every exit path, because children can survive after the command leader exits. On a timeout or an interruption, the disposable executor sends `SIGTERM` to the group, and sends `SIGKILL` to it when the leader does not exit within two seconds, before it propagates the interruption.

Applies to: `scripts/device_lifecycle_publishers.py`, `scripts/disposable_liveness_executor.py`

### Device migration

#### Preparation snapshots only the source publisher

Preparation reads only the source publication authority. The green target is not converged yet; target compare-and-swap admission happens after its gates.

Applies to: `scripts/device_migration.py`

#### The migration journal size is bounded before mutation

The plaintext source document with the migration journal is refused above `MAX_BYTES // 4` before any cross-document write. SOPS per-field encryption overhead is large, so the encrypted document can grow far beyond its plaintext size.

Applies to: `scripts/device_migration.py`

#### The encrypted intent fences the two-document commit

Before commit, the desired target document must match the journal's `target_after` fingerprint. The encrypted intent fences both halves of the commit across a crash between the source and the target write.

Applies to: `scripts/device_migration.py`

#### Reconciliation refuses unrecorded grants

Every reconciliation refuses an active grant that the journal does not record when it belongs to a migrated device, and, with more than one publisher, any unrecorded active grant on the source publisher. A newly issued grant would otherwise miss its URL update without a signal.

Applies to: `scripts/device_migration.py`

#### Rollback keeps the target delivery identity

Rollback restores the target registry but retains the target's committed `client_delivery_identity`. That identity is unrelated to peer removal and other tooling may already have consumed it.

Applies to: `scripts/device_migration.py`

#### An existing registry entry gains AWG authority with its peer

When a migrated device already has a target registry entry, the entry keeps its delivery metadata but takes `awg_binding`, `awg_private_key` and `awg_public_key_fingerprint` together with the new peer. The device's recovery authority must travel with its peer.

Applies to: `scripts/device_migration_credentials.py`

#### AWG allocation sees every address claim on the node

Address allocation for a migrated peer considers the peers of every AWG instance on the target node and the server addresses of the other instances, added as reservations that are never written as peers. Instances can have overlapping pools, so an allocation that sees only the selected instance can reuse an address that another instance already claims.

Applies to: `scripts/device_migration_credentials.py`

#### Route probes are always cleaned through owned CAS

Route probe publication is always removed through an exact owned compare-and-swap, even when the create was uncertain. A crashed process leaves only a probe that becomes unusable after five minutes.

Applies to: `scripts/device_migration_io.py`

#### Migration verification uses the frozen RPC transport

Target verification freezes the same admitted inventory, host-key pins and operator key that RPC uses, and writes them as host-scoped transport variables on the target's inventory line. Host-scoped variables outrank ambient group or configuration defaults, so ambient settings cannot redirect verification to another host or key.

Applies to: `scripts/device_migration_io.py`

### Drift inspection

#### `diff-secrets` fails closed

`diff-secrets.sh` exits non-zero on missing inputs, drift, and transport or render errors; a drift check that passes on error would hide drift. It validates the decrypted secrets file with `validate-secrets.py` (output discarded) before Ansible loads it, because Ansible's YAML errors can print secret values and the validator redacts them. It refuses a target that is not a member of the `vpn` group, because `ansible-playbook` exits successfully when a misspelled `--limit` selects no hosts. It passes no SSH port or transport options, so Ansible uses the inventory port and the pinned transport settings.

Applies to: `scripts/diff-secrets.sh`

### Disposable liveness executor and promotion

#### An already-removed partial file is tolerated

`FileNotFoundError` while removing an owned partial file is ignored. A failed writer can be interrupted after an exact cleanup already removed its partial file.

Applies to: `scripts/disposable_liveness_executor.py`

#### Lifecycle state comes from `colima list`

Profile lifecycle status and name are read from `colima list --json`, not from `colima status --json`. `colima status --json` describes drivers and sockets and does not own the lifecycle or name fields.

Applies to: `scripts/disposable_liveness_executor.py`

#### The SOPS edit is verified before replacement

After the `sops unset` edits on the temporary encrypted sibling, the file must be nonempty, decrypt, and no longer contain the client's paths before it replaces the source. A broken edit must not replace the encrypted secrets file.

Applies to: `scripts/disposable_liveness_executor.py`

#### The intent is validated against the public schema without `applied_at`

The private intent's liveness document is validated against `contract/protocol-liveness.schema.json` with `applied_at` removed from the target definition. The epoch is not published yet; inserting a fake epoch or changing the public evaluator's contract would be worse.

Applies to: `scripts/disposable_promotion.py`

#### Only the controller sets `sops_source_file`

Operator intent is validated against `INPUTS`, which excludes `sops_source_file`. The controller adds that path only after it snapshots the original intent. Operator intent must not choose the canonical source SOPS path.

Applies to: `scripts/disposable_promotion.py`

#### The cleanup manifest is not snapshotted

The controller copies the other onboarding inputs but revalidates the cleanup manifest in place, now and at finalization. The lifecycle journal binds that immutable generation's path and inode; a copy is not cleanup authority.

Applies to: `scripts/disposable_promotion.py`

#### Only controller-created plaintext is removed

The `finally` block unlinks only `onboarding-secrets.yaml` in the controller's private disposable directory; no operator-owned plaintext is removed or rewritten. If that removal fails, the controller raises `onboarding-cleanup-incomplete` without the filesystem exception. The file may remain, so finalization must not be credited, and the exception can expose private paths while the outer controller reclaims the directory.

Applies to: `scripts/disposable_promotion.py`

#### The service address is bound to the target identity

The Terraform `service_ipv4` output must hash to the target identity's `public_service_address_sha256`. The target binds the client endpoint, and the sentinel probes that address.

Applies to: `scripts/disposable_promotion.py`

#### Completed reuse does not reopen the AWG key

Reuse of a completed installation relies on the ciphertext identity and never reads the AWG private key again. The ciphertext binds the enrolled key, and preflight already compared the decryption capability and the key with the deployment plaintext.

Applies to: `scripts/disposable_promotion.py`

### Fleet inspection, maintenance and rotation

#### Inspection admits every host before the first connection

`fleet-inspect.py` selects the hosts, which admits each private key, builds the SSH command of every selected host, which admits the known-hosts file, and reads the collector source before it contacts the first host. An invalid local input then refuses the run with no remote contact, instead of after a partial collection.

Applies to: `scripts/fleet-inspect.py`

#### Listener addresses drop the IPv6 zone

The `%scope` suffix of an `ss` address is removed before the brackets are stripped, and only the address part is validated and emitted. `ss` prints scoped listeners as `[fe80::1]%eth0:546`; stripping brackets first leaves the scope attached, and the report does not need interface names.

Applies to: `scripts/fleet_inspection.py`

#### `ExecMainExitTimestamp` is parsed, not passed through

The systemd timestamp is parsed with a fixed `strptime` format and emitted normalized; an unparseable value becomes `None`. Remote free-form text must not reach the report.

Applies to: `scripts/fleet_inspection.py`

#### Inventory validation can skip the SSH key

With `read_key=False`, `select_hosts` takes the private key path verbatim instead of opening it. The ops-repository input checks validate inventories on machines where the key file is absent.

Applies to: `scripts/fleet_inspection.py`, `scripts/ops_deploy_inputs.py`, `scripts/ops_deploy_promotion.py`

#### A plaintext cleanup failure retains the material

When the canonical clean does not complete, fleet maintenance tries the retained plaintext cleanup once. If that also raises, it leaves the material in place with cleanup `failed`. In both cases it records the status `failed` and raises `plaintext-cleanup-failed`. Foreign or changed material must not be deleted blindly, and the failure must still be reported.

Applies to: `scripts/fleet-maintenance.py`

#### The status journal read tolerates an unlinked inode

The status reader accepts `st_nlink` of 0 or 1 on the opened `journal.json`. Writers replace the complete immutable inode atomically, so the inode a reader holds may already be unlinked.

Applies to: `scripts/fleet-maintenance.py`

#### The rotation health path is resolved lexically

`health.config` is made absolute with `os.path.abspath` relative to the plan directory, not `realpath`. Dry-run must never follow symlinks or open health inputs.

Applies to: `scripts/fleet_rotation.py`

#### Journal replacement keeps a recoverable pending fence

Before it replaces the rotation journal, the writer re-reads the previous journal through private regular-file admission, writes it into an `O_EXCL` private pending file and syncs it. The pending file is removed only after the replace and a directory sync. If writing fails and the pending file is gone, because the final directory sync failed after the unlink, the writer recreates it with the previous content so that a visible refusal marker stays beside the durable prior journal. An error while recreating it is ignored and the original exception is raised, because that exception already refuses the invocation. The [protocol liveness reference](../reference/protocol-liveness.md) states the operator meaning of the retained `.pending` file.

Applies to: `scripts/fleet_rotation.py`

### Small operator tools

#### DoH lookup never leaves encrypted transport

The resolver URL must be `https`, or `http` with a loopback host, because plain HTTP to loopback never leaves the host. Redirects are refused, since one could leave HTTPS, and `http` requests disable proxies, since a proxy would read the plain loopback request.

Applies to: `scripts/doh-lookup.py`

#### DoH accepts DNS status 0 and 3 only

Status 0 and status 3 (name does not exist) are answers; any other status fails the lookup. A missing record is a valid answer, unlike `SERVFAIL` or `REFUSED`.

Applies to: `scripts/doh-lookup.py`

#### TXT quoting is normalized

TXT data is joined from its quoted strings when present, and used raw otherwise. TXT data is one or more quoted strings, and resolvers differ on whether they keep the quotes.

Applies to: `scripts/doh-lookup.py`

#### QR files are owner-only from creation

QR emission sets `umask 077` before it writes anything, writes the PNG to a `mktemp` sibling, sets mode `0600` and renames it over the output path. A QR code encodes a device URI, a bootstrap URL or a full client profile, all of which carry access material. An existing output from an older run can be mode `0644`, and writing into it would expose the new payload with the old mode; the rename gives a new `0600` inode.

Applies to: `scripts/emit-qr.sh`, `scripts/issue-bootstrap.sh`

#### The drift path list mirrors the deploy identity

The intentional-drift `git log` covers `ansible`, `scripts`, `requirements.yml` and `terraform`: the paths that `scripts/deploy-source-identity.sh` hashes plus Terraform. The two lists must stay in sync.

Applies to: `scripts/drift-since-tag.sh`, `scripts/deploy-source-identity.sh`

#### The help recipe parser spans blank lines

The `help` recipe regex accepts blank lines and continues until the next non-indented line. GNU Make ignores blank lines inside a recipe, so the help list continues past them.

Applies to: `scripts/docs-reference.py`

#### Alert evidence accepts Alertmanager and Prometheus shapes

Alert state is read from `status.state` for Alertmanager lists and from `state` for Prometheus lists, and both `active` and `firing` count. Alertmanager reports `status.state: active`; Prometheus reports a top-level `firing` only after the rule's `for` hold has passed.

Applies to: `scripts/field-analytics-evidence.py`

## Consequences

A change to this code must keep private material (worker sources, requests, command output, proxy credentials, AWG keys) out of argv, results and diagnostics; keep every owned process group, temporary file and plaintext file under its owner's cleanup on every exit path; and keep journals, intents and fingerprints as fences that a crash or a changed input cannot bypass. Probe verdicts must stay based on evidence gathered after the state change, with deterministic tokens and strict parsers that refuse unknown shapes instead of inferring absence.

Ignoring these decisions breaks specific guarantees. Credentials leak through process listings or world-readable QR files. A revoked variant or peer stays usable, or a revocation is credited from a stale session, a randomly ordered peer list or a misparsed configuration. A crash between migration commits leaves the source and target documents disagreeing. A drift check passes on error or on an empty host selection. A cleanup failure is credited as success.

## Alternatives considered

- Hashing the AWG peer list in the order `awg show` prints it: rejected because amneziawg-go orders peers randomly.
- Inserting a placeholder `applied_at` epoch, or changing the public liveness evaluator's contract, to validate the promotion intent: rejected as worse than validating against the schema with `applied_at` removed.
- Snapshotting the cleanup manifest like the other onboarding inputs: rejected because the lifecycle journal binds the original path and inode, and a copy is not cleanup authority.
- Resolving the rotation health path with `realpath`: rejected because dry-run must not follow symlinks.
- Relying on the system trust store for Xray probes: rejected because Xray uses its bundled roots.
- Using `colima status --json` for lifecycle state: rejected because it does not own the lifecycle and name fields.

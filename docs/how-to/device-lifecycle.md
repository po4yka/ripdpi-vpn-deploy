# Issue, refresh or revoke a device

> **Status:** Current · **Type:** how-to · **Tier:** CORE · **Reviewed:** 2026-11-05

## Purpose and scope

Use one private operation manifest to issue a device, refresh every active subscription, or revoke its credentials across the complete declared fleet. The controller preserves unrelated devices and server identities. It does not provision nodes or change provider resources.

Issuance creates device credentials only for the selected enabled transports. The private recipient artifact contains the subscription URL, rendered profile, AWG configurations with the device private key, and any Naive URI. Refresh keeps each existing URL, format and expiry. Revocation removes matching credentials from all declared authorities, including disabled variants and former migration sources. It also revokes all discovered subscription grants.

```mermaid
flowchart LR
    plan -->|approval digest| prepare
    prepare -->|encrypted intent| run
    run -->|interrupted| resume
    resume --> run
    run -->|checks pass| complete
    status -.->|reads stored evidence| run
```

## Preconditions

Use a clean committed checkout with its pinned toolchain, at the source revision deployed on every node: runtime adoption runs `make verify`, which fails on source drift. Each inventory VPN node must have one distinct encrypted SOPS document. Supply the complete strict inventory and pinned SSH host keys. Every configured or retained subscription publisher must appear in the manifest and support the migration publisher protocol. Drain active single-use bootstrap grants first. Reconcile an unexpected retained publisher before starting a device operation.

Read the local operator kit contract before collecting private inputs. Keep the manifest and encrypted documents owner-only. The new recipient artifact must have an unused path in a directory with mode `0700`. The controller refuses to overwrite it. An exact-byte artifact from the same operation can be resumed.

Prepare a JSON manifest with these exact fields. Do not commit its values.

| Field | Required content |
|---|---|
| `schema_version`, `id` | Version `1` and a new lowercase operation UUID |
| `action`, `device` | `issue`, `refresh` or `revoke`, and the exact device name |
| `inventory`, `known_hosts` | Absolute private input paths |
| `journal_host` | One declared provider/environment host identity |
| `nodes` | Every inventory VPN node: `host`, `alias`, `cohort`, `secrets_file`, `awg_instance`, `xray_cohorts`; optional `overrides` |
| `publishers` | Every publisher: `host`, `directory`, HTTPS `origin` |
| `delivery` | For issue/refresh: `hosts`, `awg_host`, `format`, `expires`, `output`; for revoke: `null` |
| `probe` | Controlled HTTPS `url`, expected 2xx `status`, exact `body_sha256`, and `timeout_seconds` from 1 to 30 |

`overrides` is an absolute path to an owner-only YAML mapping of the operator variables that the node needs for a deployment, such as `public_site_canonical_url`. It must pass `scripts/validate-ansible-extra-vars.py` and cannot set `ansible_host`, `ansible_port` or the device revocation variables. The operation passes it as the Ansible extra variables and to the certificate check, and binds its content to the approval and the operation journal, so `prepare`, `run` and resume refuse a file that changed after review. Use `null` for an unused `awg_instance`; use an empty list for absent named Xray cohorts. Select memberships explicitly when named cohorts exist. Delivery format is `ripdpi`, `singbox`, or `native`. Native delivery supports AWG/Naive-only cohorts and writes official-client configurations without a subscription URL. It requires an empty expiry and a private output path for both issue and refresh. The publisher list may be empty when the fleet has no configured publishers. Without a publisher, `ripdpi` and `singbox` delivery is private: the artifact holds the rendered profile and AWG configurations, has no subscription URL, and no grant is published. Private delivery requires an empty expiry and a private output path for both issue and refresh. Select the AWG host explicitly for multi-host AWG delivery. Empty expiry means no expiry; otherwise use a date or RFC 3339 instant. Refresh preserves each grant's own expiry. For subscription refresh, `output` must be `null`.

The probe origin must serve stable bytes and be reachable through each selected transport. Managed nodes need their canonical protocol binaries. AWG probing uses an owned network namespace and requires its canonical toolchain and TUN. A missing tool, unavailable node or failed cleanup leaves the operation pending.

## Authorization

Obtain approval for the exact device, fleet nodes, publishers, credential action and recipient delivery. A source PR does not authorize these live steps. The preview digest binds the source revision, manifest, full authority documents (including operation history) and publisher snapshots. Review it again if those inputs change.

## Steps

1. Set `DEVICE_MANIFEST` to the private manifest path and inspect the operation:

   ```bash
   make device-lifecycle ACTION=plan DEVICE_MANIFEST="$DEVICE_MANIFEST"
   ```

2. Review the device, affected protocol categories, publisher counts and source identity. Set `DEVICE_APPROVAL` to the returned approval digest, then prepare the encrypted intent:

   ```bash
   make device-lifecycle ACTION=prepare DEVICE_MANIFEST="$DEVICE_MANIFEST" DEVICE_APPROVAL="$DEVICE_APPROVAL"
   ```

3. Apply and verify the exact prepared operation:

   ```bash
   make device-lifecycle ACTION=run DEVICE_MANIFEST="$DEVICE_MANIFEST"
   ```

4. After an interruption, retain the same manifest and source checkout:

   ```bash
   make device-lifecycle ACTION=resume DEVICE_MANIFEST="$DEVICE_MANIFEST"
   ```

   When a source defect stops the operation before any node adopted it, a source fix can resume it. Deploy the reviewed fix to every manifest node, so that runtime adoption sees no source drift. Then run `status` from the clean fix checkout and set `DEVICE_APPROVAL` to its `source_rebind_approval`. That digest binds the operation, its manifest and the previous and new source identities. Resume with the approval:

   ```bash
   make device-lifecycle ACTION=resume DEVICE_MANIFEST="$DEVICE_MANIFEST" DEVICE_APPROVAL="$DEVICE_APPROVAL"
   ```

   For a revocation, the rebind also renews the revocation intent. A node that already accepted the earlier intent starts a new revocation for the renewed one. A node that holds an unfinished earlier revocation refuses it until that revocation is recovered. When the journal records any node as adopted, `status` reports no rebind approval and a source change still refuses.

5. Inspect recorded progress without claiming a new runtime observation:

   ```bash
   make device-lifecycle ACTION=status DEVICE_MANIFEST="$DEVICE_MANIFEST"
   ```

## Expiry and publisher limits

If an unfinished issue expires, run `ACTION=status` with the original manifest. Review the device and fleet and obtain approval to revoke the partial issue. Set `DEVICE_APPROVAL` to `expiry_recovery_approval` from that status and run `ACTION=resume` with both variables as above. This converts the same journal to a revocation. It removes credentials, blocks the issued token even if publication was interrupted, and requires the normal revocation checks. If interrupted again, resume the same manifest. Do not distribute an artifact from the expired issue. After revocation completes, use a new operation ID for a new issue.

Refresh preserves the canonical token and each link's expiry. It requires the full `token_sha256` in the registry and a matching publisher grant with the same expiry. Revoke and issue again if the registry holds only a prefix. If a grant expires during refresh, the controller skips that grant and reports it in `grants_expired`. It continues to check the other grants.

Each publisher accepts up to 256 subscription documents and 2 MiB of document bytes in total. Prepare checks the proposed changes before it writes an intent. Temporary revocation and route probes have separate bounded space so that a full publisher can still revoke access.

The encrypted journal host keeps one full operation and up to 63 earlier completion records. When you prepare a new operation, the controller replaces completed journals with the operation ID, device, action and digests of the manifest and result. It discards the old credential copies, grants and delivery artifacts from that journal. An unfinished operation blocks preparation. Resume it with the original manifest.

Use a new UUID for each operation. The controller rejects an ID in the retained history. After an ID leaves the history, a new plan and approval are still necessary. A previous approval cannot authorize a new intent.

Before it saves the intent, the controller checks the projected journal against the 2 MiB limit and validates each proposed authority document with its SOPS recipients. Each encrypted document must fit in 4 MiB. A capacity failure during preparation leaves the current journal intact.

## Verification

Completion requires exact encrypted postimages, canonical runtime adoption and fresh native access checks. Issuance and refresh require authenticated traffic. Revocation requires absent runtime credentials plus rejected old authenticated traffic, a healthy independent HTTPS control and confirmed probe cleanup. A timeout or a generic connected state is insufficient. Revocation reconciles every declared runtime even when its source document no longer has a device row. If only published grants remain after prior cleanup, it still revokes them and verifies canonical runtime state on every node. `native_credential_profiles` reports the number of retained credential profiles available for native checks; zero does not claim an old-key traffic probe.

The publisher check first serves an owned private canary through the exact TLS origin. Revocation then adds its hash through the canonical authority and must make the running HTTP route reject it. Snapshot flags alone cannot complete revocation. The canary contains no VPN access credentials; its revoked hash and private encrypted intent remain available for reconciliation. The owned canary document is removed with an exact-byte compare-and-swap after denial is proven; its revocation tombstone remains. A retained publisher can be declared after its cohort disables subscription hosting. Revocation updates its existing authority without installing or starting a listener. It must still pass the positive and negative TLS checks.

`complete` records the finished operation. Running or resuming the full journal repeats runtime and native checks. `status` reports stored evidence only. For a retained earlier operation, `status` sets `archived` to `true` and the controller refuses to run or resume it. Server-side native checks do not prove delivery to a physical device or reachability from its access network. Deliver the private artifact through the approved channel and record any separately requested device acceptance.

## Rollback

> [!WARNING]
> Revocation is not reversible. A new issuance is a new authorized action.

Do not restore revoked credentials automatically. A failed or interrupted action retains encrypted intent and completed per-node steps. The runtime barrier binds the operation UUID and immutable intent digest, quiesces a failed candidate and forbids compensation to credentials removed by an accepted revocation. Resume the same operation after resolving the reported boundary. Do not delete its journal to regenerate keys or tokens. An input conflict requires explicit reconciliation. A separate new issuance is a new authorized action.

## Evidence to record

Record the operation UUID, action, source revision, categorical phase and check outcomes. Keep manifest contents, subscription URLs, tokens, passwords, private keys, payloads and raw command diagnostics out of public records. Never mark a partial or unavailable-node result as complete.

# 0035 — Ops CI delivers client configurations as age ciphertext to a recipient key kept in the encrypted registry

> **Status:** Current · **Type:** decision · **Tier:** —

Status: Accepted — 2026-12-14

## Context

CI prepares `issue-device`, `revoke-device` and `rotate-credentials` offline in the ops repository's encrypted secrets documents. A new or rotated credential is useless to a device until the device has a client configuration that contains it, and a rotation cuts off every device on the node until that happens. Earlier, `rotate-credentials` was refused for this reason. An `issue-device` request already carries a validated age recipient key, but CI used it for nothing, and a rotation request carries no device parameters at all.

## Decision

- **Where the recipient is kept.** `issue-device` writes the recipient to `client_registry.<device>.delivery_recipient` in the SOPS document of every target. A rotation and a later `deliver-device` read it from there. A revocation removes it. The key is not kept in the request file: a rotation request names no device, and the request files are plain Git history that anyone with repository access reads. It is not kept in a separate catalog file either, because that would be a second authority to keep in step with the registry, and the registry already decides which devices exist and which hosts carry them. It is a public key, but it links a device name to a key owner, so it stays encrypted with the rest of the registry.
- **Delivery is its own reviewed request.** A `deliver-device` request (optional parameter `device`; without it, every active device of the targets) reads the merged secrets documents, so it can only deliver credentials whose pull request the owner has merged. The owner files it after the `deploy` that activates those credentials succeeds, so that a device does not receive a configuration that no node accepts yet. CI cannot see from the request whether that deploy ran, so this order is a procedure in the how-to and not a gate. Putting delivery inside the preparation job would run it before the owner has reviewed the prepared documents, and a configuration cannot be taken back once it is downloaded.
- **Ciphertext only, before anything is written.** The configuration is built in memory, piped to `age --armor --recipient`, and only the armored ciphertext is written to a new owner-only directory. A check (`ops_client_delivery.py check`) refuses any file that is not strict age armor with an expected name, and it runs before the upload step. The artifact keeps 3 days. The logs list device names and file names only.
- **Rotation refuses without a recipient.** `rotate-credentials` refuses with `rotation-device-without-recipient` if one active device on the targets has no recipient, because that device would lose service and CI could not hand it the new configuration. Devices issued before this decision get their recipient from a reviewed `set-recipient` request, which writes only that field, or from a revocation and an issue under a new name; there is no compatibility path that guesses a key.
- **Format.** CI delivers sing-box for REALITY and Hysteria2, Xray for XHTTP and per-node AmneziaWG and Naive files. The same renderer must successfully encrypt all files in memory before preparation writes new credentials. The RIPDPI bundle needs a node address that a trusted filtered-side vantage has attested, and CI has no such vantage. Bypassing the admission check would weaken a gate, so the bundle stays a local operator output until the attestation reaches the ops repository.

## Consequences

- A recipient key must be a long-lived key that the device owner controls. A lost key means a re-issue, not a recovery.
- The secrets schema gains one optional registry field, `delivery_recipient`; the live lifecycle code ignores it.
- The registry holds the same recipient in each target document, and a rotation or delivery refuses a device whose hosts differ from the targets.

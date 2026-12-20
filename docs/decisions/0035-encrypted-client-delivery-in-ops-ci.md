# 0035 — Ops CI delivers client configurations as age ciphertext to a recipient key kept in the encrypted registry

> **Status:** Current · **Type:** decision · **Tier:** —

Status: Accepted — 2026-12-14

## Context

CI prepares `issue-device`, `revoke-device`, `set-recipient` and `rotate-credentials` offline in the ops repository's encrypted secrets documents. A new or rotated credential is useless to a device until the device has a client configuration that contains it, and a rotation cuts off every device on the node until that happens. Earlier, `rotate-credentials` was refused for this reason. An `issue-device` request already carries a validated age recipient key, but CI used it for nothing, and a rotation request carries no device parameters at all.

## Decision

- **Where the recipient is kept.** `issue-device` writes the recipient to `client_registry.<device>.delivery_recipient` in the SOPS document of every target. A rotation and a later `deliver-device` read it from there. A revocation removes it. The public key remains visible in the original request in Git history. The encrypted registry is the authority for delivery. It identifies each device, its hosts and the current recipient. A separate catalog would duplicate that authority.
- **Delivery is its own reviewed request.** A `deliver-device` request (optional parameter `device`; without it, every active device of the targets) reads the merged secrets documents, so it can only deliver credentials whose pull request the owner has merged. The owner files it after the `deploy` that activates those credentials succeeds, so that a device does not receive a configuration that no node accepts yet. CI cannot see from the request whether that deploy ran, so this order is a procedure in the how-to and not a gate. Putting delivery inside the preparation job would run it before the owner has reviewed the prepared documents, and a configuration cannot be taken back once it is downloaded.
- **Ciphertext only, before anything is written.** The configuration is built in memory, piped to `age --armor --recipient`, and only the armored ciphertext is written to a new owner-only directory. A check (`ops_client_delivery.py check`) refuses any file that is not strict age armor with an expected name, and it runs before the upload step. The artifact keeps 3 days. The job summary lists the device and file names. The suffix identifies the client format.
- **Rotation refuses without a recipient.** `rotate-credentials` refuses with `rotation-device-without-recipient` if one active device on the targets has no recipient, because that device would lose service and CI could not hand it the new configuration. For an active device without a recipient, use a reviewed `set-recipient` request for exactly its hosts. CI checks all registry copies and tests delivery before it stores the public key. Only the recipient field changes in the registry. No deploy is necessary. To replace an existing key, revoke the device and issue it under a new name.
- **Format.** CI builds all files for each device. It uses sing-box for REALITY and Hysteria2, native Xray for XHTTP, and separate files for AmneziaWG and Naive on each node. One device can use several formats. Before issuance, recipient registration or rotation, the delivery code must encrypt every required file in memory with the proposed recipient. Preparation discards the trial ciphertext. The RIPDPI bundle needs a node address that a trusted filtered-side vantage has attested, and CI has no such vantage. Bypassing the admission check would weaken a gate, so the bundle stays a local operator output until the attestation reaches the ops repository.

## Consequences

- A recipient key must be a long-lived key that the device owner controls. If the owner loses that key, issue the device again under a new name.
- The secrets schema gains one optional registry field, `delivery_recipient`; the live lifecycle code ignores it.
- Each registry copy must contain the same recipient and ordered host list. Rotation and delivery require all hosts of each affected device.

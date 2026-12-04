# 0023 — Tailnet promotion, recovery and secrets-check script decisions

> **Status:** Current · **Type:** decision · **Tier:** —

Status: Accepted — 2026-12-04

## Context

The operator scripts under `scripts/` run the Tailnet network promotion (controller, executor, guest helper and Terraform adapter), the Tailnet bootstrap probe and firewall foundation, the node-side Tailnet management journal, the staging Tailnet recovery harness, the SSH baseline controller, the staging cleanup guard, the state lock probe, the decrypted-secrets spot check and the hardware age enrollment. Some of their non-obvious choices were recorded only as source comments. The comment ban removed those comments. This record keeps the decisions that no other document holds.

Related decisions that already have a home are not repeated here: [the scripts design notes](../../scripts/DESIGN-NOTES.md) (Tailnet and SSH recovery sections), [the Tailnet management how-to](../how-to/tailnet-management.md), [the tailnet-management role notes](../../ansible/roles/tailnet-management/CLAUDE.md), [the protocol-liveness reference](../reference/protocol-liveness.md) for the payload probe origin and for promotions without a public listener, [the secrets reference](../reference/secrets.md) for the hardware enrollment terminal and per-file SOPS rules, [the real-deploy how-to](../how-to/ci-real-deploy.md) for the staging cleanup registry home, and [0025](0025-operator-script-decisions.md) for the mixed hybrid and classical age recipient finding in ops-repository validation.

## Decision

### Secrets checks

#### Spot-check findings name the field, never the value

Each finding of the decrypted-secrets spot check carries only the field path and a fixed diagnostic. No value and no part of a value goes into a message. Invalid YAML reports only the exception type, with no traceback and no file content, because YAML error messages can quote the input. An invalid REALITY `short_id` reports only `non-hex` or `wrong-length` and its length, because `short_id` is a per-device credential. Password findings report at most the length. Operators redirect this output to log files, and a value there would defeat the SOPS-at-rest model. The deploy controller and `pre-deploy-check` (a prerequisite of `make verify`) run the script on the real decrypted secrets file unless the operator skips the precheck.

Applies to: `scripts/spot-check-secrets.py`.

#### Hardware enrollment refuses mixed hybrid and classical recipients

The hardware age enrollment refuses a recipient list that mixes `age1pq1` hybrid recipients with classical recipients (`mixed-hybrid-and-classical-recipients`). A classical recipient beside a hybrid one keeps the document decryptable by a classical key, so the post-quantum protection has no effect. Ops-repository validation reports the same mix as a finding ([0025](0025-operator-script-decisions.md)).

Applies to: `scripts/setup_yubikey_age.py` (`age_recipients`).

### Timing budgets and shared constants

#### The promotion proof timeout is the evaluator deadline plus 15 seconds

`PROMOTION_PROOF_TIMEOUT_SECONDS` is 615. The proof script gives its evaluator child a 600-second deadline (`EVALUATOR_TIMEOUT`). The extra 15 seconds give the wrapper bounded time to clean up and serialize its result before the remote transaction can expire.

Applies to: `scripts/sshd_transaction_limits.py`, `scripts/tailnet-network-promotion.py`, `scripts/sshd-promotion-proof.py`.

#### The Tailnet promotion lease covers the longest bounded path

`TRANSACTION_LEASE_SECONDS` (2955) starts when the guest creates its deadline. It is the sum of the longest forward path and the rollback path from the last safe point:

- the prepare response and the guest apply, status and confirm calls (4 command timeouts of 90 seconds);
- three provider commands on the success path;
- four public and Tailnet connectivity checks (30 seconds each);
- the promotion proof (615 seconds);
- six guard RPCs and two controller return-path stages (8 guard RPC timeouts of 90 seconds);
- at the last safe point, one guest rollback, three provider rollback commands, one normal guard RPC and one rollback guard RPC, whose own timeout is 3 × 90 + 90 seconds;
- a 60-second completion margin for bounded calls that return just before their timeout.

A shorter lease can expire during a legitimate forward or rollback path.

Applies to: `scripts/tailnet-network-promotion.py`; `tests/unit/test_tailnet_network_guest.py` lists the stages.

#### Node-side modules carry literal copies of controller constants

A module that runs on the node cannot import the controller tree, because that tree is not installed on nodes. It keeps a literal copy of the controller value:

- `MAX_TIMEOUT` in the guest helper equals `TRANSACTION_LEASE_SECONDS` and the controller `PREPARE_TIMEOUT`; `tests/unit/test_tailnet_network_guest.py` keeps them equal.
- `ROUTE_DENY_V4` in the node-side Tailnet management module equals `IPV4_DENY` in `scripts/transport_destination_policy.py`; `tests/unit/test_tailnet_management.py` keeps them equal.
- `MAX_CANDIDATE` in the guest helper equals the controller value (see the next decision). No test compares the two, so change both together.

Applies to: `scripts/tailnet-network-guest.py`, `scripts/tailnet_management.py`, `scripts/tailnet-network-controller.py`.

#### The firewall candidate ceiling fits the guest stdin frame

The raw candidate ceiling `MAX_CANDIDATE` is 49125 bytes. The guest reads one bounded 65536-byte stdin frame. Base64 expansion of 49125 bytes gives 65500 bytes, and the canonical JSON request with its timeout field uses the rest. A larger candidate overflows the frame.

Applies to: `scripts/tailnet-network-controller.py`, `scripts/tailnet-network-guest.py`.

### Failure reporting

#### Cleanup errors never replace the original failure

When a write, publication or controller step fails, the cleanup that follows ignores its own `OSError` (and `UnicodeError` for receipt encoding). The original error, or the typed refusal that wraps it, propagates. The original failure is the actionable result.

- The SSH baseline controller ignores a failed unlink of its temporary file and a failed write of its private failure receipt.
- The Tailnet management journal ignores a failed unlink of an unpublished temporary file and raises `tailnet-recovery-state-write-failed`. A random-name temporary file is never recovery state and is never reused.
- When writing the auth file fails, a failed removal of the partly written file is ignored and the step raises `tailnet-auth-file-failed`. The file is under `/run` (tmpfs), so a reboot clears it.
- The staging recovery harness closes the control descriptor best effort, after it has killed the pending child or tried to.

Applies to: `scripts/sshd-baseline-controller.py`, `scripts/tailnet_management.py`, `scripts/staging-tailnet-recovery.py`.

#### Remote helper commands replace only the fixed remote command

A controller that runs a helper on the node takes `fleet_inspection.ssh_command` and replaces only its last element, the fixed remote command. It never appends a second command. `fleet_inspection` owns the strict transport and pinned-host options. An appended command leaves the original remote command in place and changes what runs on the node.

Applies to: `scripts/tailnet-network-controller.py`, `scripts/sshd-baseline-controller.py`.

### Staging cleanup and recovery exercises

#### Only a torn initial reservation is releasable

In the `reserving` phase, the guard releases the evidence file only when it is a prefix of the journaled initial reservation, or that reservation partly overwritten in place by its identity-binding rewrite (a prefix of the rewrite followed by the rest of the initial bytes). A torn later apply or absence receipt is never read as pre-apply state.

Applies to: `scripts/staging-cleanup-guard.py`.

#### The pending child reports only categorical exit codes

The forked child that drives bootstrap to `pending` never unwinds into the bootstrap rollback path and prints no diagnostics. It reports through exit codes only:

| Code | Meaning |
|---|---|
| 71 | An exception reached the child. |
| 72 | `bootstrap.run` returned. The harness must kill the child before confirmation, so completion means the harness failed. |
| 73 | The parent died. The control pipe read EOF before or after the pending marker was written, or the marker write raised `BrokenPipeError`. |
| 74 | Unexpected control data or a short marker write. |

The parent can die after the fork, or between the liveness poll and the marker write. A direct `os._exit` in that case stops `bootstrap.run` from treating the exit as rollback work.

Applies to: `scripts/staging-tailnet-recovery.py`.

#### The controller-loss scenario records a second recovery baseline after pending

The controller-loss scenario records the recovery unit invocation before enrollment and again right after the child reaches `pending`. Autonomous recovery counts only when the later invocation differs from both. Enrollment itself runs the recovery service once, and comparing with the pre-enrollment baseline alone would count that invocation as the later autonomous timer recovery.

Applies to: `scripts/staging-tailnet-recovery.py`.

### State backend lock probe

#### The lock probe uses three isolated identities against the real backend

Before a state migration, the probe proves OpenTofu backend locking on the state bucket with a disposable encrypted root under `state/_probe/` and three identities:

- `writer` creates the state and holds the lock during a slow apply;
- `other-writer` must fail to take the lock while it is held, then re-acquires it and inspects the retained versions;
- `reader` must plan with `-lock=false` and must fail to take the lock.

A failed probe keeps local state authoritative, so the probe exercises contention, re-acquisition and read-only planning on the real backend. Each identity and the state passphrase reach `tofu` only through nested `sops exec-env` calls, and the probe prints nothing secret. Exit status is 0 when every check passes, 1 when a check fails and 2 on a usage error.

Applies to: `scripts/state-lock-probe.sh`.

### Tailnet network promotion

#### Executor authority

- The executor identity includes a SHA-256 over a versioned label and the provider token. This binding lives in memory or in the mode-0600 daemon state and is never a promotion receipt. A later credential cannot arm an executor daemon that inherited the provider authority of an earlier controller.
- Terraform is the only provider client. The provider token exists only in the executor process environment. Receipts, the socket protocol and the argv carry identities and digests only, so the token cannot leak through files, peers or process listings.
- Only the executor daemon owns the armed receipt and runs the canonical rollback apply after recovery. It sets the adapter's `_rollback_armed` flag for that apply. No second party can apply or terminalize the provider rollback at the same time.

Applies to: `scripts/tailnet-network-controller.py`, `scripts/tailnet-network-executor.py`.

#### A socket path is never proof of a live executor

After the controller spawns the executor, it accepts only a handshake that carries that daemon's exact identity. If the socket does not prove that it belongs to the child, the controller terminates the child and refuses. It never arms because the socket path exists, because the path can belong to another controller or a stale daemon. When `daemon.json` exists without a socket, the controller runs the same verified stale-artifact cleanup with `socket_required=False`. An executor can die after its durable PID write and before the socket bind, and that leftover must not block or confuse later runs.

Applies to: `scripts/tailnet-network-controller.py`.

#### Every mode loads the encrypted backend environment

The controller calls `backend_environment()` in every mode, not only in apply mode. Plan and `state pull` read the encrypted remote backend in a dry run too, so they need the backend credentials and the state passphrase.

Applies to: `scripts/tailnet-network-controller.py`.

#### The forward apply and the deadline reconciliation share one provider lock

The forward apply and the deadline reconciliation both act only while they hold the same provider transaction lock. After the forward path takes the lock, it reads the exact durable lease again and refuses if the lease changed or expired. Only then can Terraform make the public change. Deadline expiry also reads the receipt again under that lock. A lease that expired or was terminalized while a caller waited for the lock is never applied, and a stale read can never terminalize a forward publication that is in progress.

Applies to: `scripts/tailnet-network-promotion.py`, `scripts/tailnet-network-executor.py`.

#### Client failures never stop the executor

The executor ignores `BrokenPipeError`, `ConnectionError` and socket timeouts when it sends a response. The receipt transition is durable before the response, so a disconnected client cannot undo it and gets the state on its next request. An `OSError` or timeout on one connection continues the serve loop. A hostile or partial client must not prevent deadline recovery of the provider rollback.

Applies to: `scripts/tailnet-network-executor.py`.

#### The bounded child's exit status decides success

When writing the request to a bounded child raises `BrokenPipeError`, the adapter marks the request as sent and lets the exit status decide. The child can close stdin before it reads the whole request.

Applies to: `scripts/tailnet-network-promotion.py`.

#### Saved plans are rewound before use and closed before the adapter

The adapter seeks a saved plan descriptor to offset 0 before it passes the `/dev/fd` (Darwin) or `/proc/self/fd` (Linux) path to `tofu`. On Darwin `/dev/fd` shares the descriptor offset, and OpenTofu reads the plan sequentially, so a second read would start at end of file. The adapter closes and clears saved plans before it closes the provider target and the trusted executable. Saved plans are capabilities and must not outlive the adapter that owns the provider authority.

Applies to: `scripts/tailnet-network-promotion.py`.

#### Every staged snapshot directory is mode 0700

Every directory in the staged Terraform snapshot is set to mode 0700 before publication. `mkdir(parents=True)` applies the requested mode only to the leaf directory, so intermediate directories otherwise get a mode from the umask.

Applies to: `scripts/tailnet-network-promotion.py`.

#### The target identity hashes the client service address

The target identity hashes the Terraform `service_ipv4` output, the client service address. The deploy controller hashes the inventory `vpn_service_address`, which inventory rendering takes from the same output. A different address makes the identities of the two tools disagree.

Applies to: `scripts/tailnet-network-promotion.py`, `scripts/deploy-controller.py`, `scripts/render-inventory.sh`.

#### Committed cleanup debt is released only after revalidation

When the current state is `committed-cleanup-debt`, the guard transition was committed but its local response was lost. The adapter validates the persisted guest receipt and the promotion proof again before it releases that transition. A release without this check can accept evidence that no longer matches.

Applies to: `scripts/tailnet-network-promotion.py`.

#### Public SSH and SFTP are proven before the Tailnet path

After the provider and guest apply, a fresh SSH and SFTP check on the public address runs before the same check on the Tailnet address. Public management access must be intact before the promotion relies on the Tailnet path. Both commands keep the same pinned `HostKeyAlias` whatever the transport address is.

Applies to: `scripts/tailnet-network-promotion.py`.

### Tailnet network guest helper

- **State directory races resolve through no-follow checks.** If `mkdir` of the state directory raises `FileExistsError`, the guest continues. The following no-follow ownership and mode checks decide whether the directory is safe. A concurrent creator can win the race, so creation does not establish trust.
- **The receipt is committed before the initialization marker.** The guest saves `transaction.json` before it publishes the `initialized` marker. The receipt is the recovery authority. A marker written first can leave a marker-only state if the process exits before the receipt is committed.
- **Boot rollback relies on exact file restoration.** During boot rollback the guest skips runtime reload, readback and fence-drift comparison. At boot the earlier resolver, routes and sshd fence may not exist yet. Exact file restoration is the authoritative boundary, and `nftables.service` loads the validated configuration later.

Applies to: `scripts/tailnet-network-guest.py`.

### Tailnet bootstrap probe

- **The probe reuses the installed domain parser.** It loads the installed `tailnet_management.py`, after it verified those exact bytes, and uses its parser for schema validation. That parser writes nothing, so the read-only preflight has no second parser that can diverge.
- **A legacy SSH anchor falls back to the single final drop.** The legacy candidate inserts the bootstrap SSH rules (Tailnet overlay and approved public sources) at the first existing SSH allowance of the managed input chain. When the chain has none, they go only immediately before its single final `counter drop`, after all other controls. Any other layout refuses with `legacy-ssh-anchor-unsupported`. A source-restricted managed policy can have no SSH allowance yet, and an earlier insertion would bypass existing controls.
- **Legacy lease receipts are checked against the effective rules.** The probe computes the expected lease rules again from the binding's public sources. The effective rules that carry the lease marker must equal both those rules and the receipt's `leased_rules`, and the remaining rules must equal the base policy. Receipt data alone is not authorization.
- **`/proc/net` addresses are decoded as native-endian 32-bit words.** The kernel prints each native-endian 32-bit word as hexadecimal. A byte-order-naive decode gives reversed addresses on little-endian hosts.

Applies to: `scripts/tailnet_bootstrap_probe.py`.

### Tailnet bootstrap firewall foundation

#### Observer container egress stays narrow and has an explicit return path

In `telegram` mode the observer foundation renders an explicit `oifname "docker0" ct state established,related accept` rule. Kuma runs on the default Docker bridge, and this forward chain has no generic established/related accept, so replies are dropped without it. The Telegram API destination must be one canonical global IPv4 network with a prefix length of at least 16. It represents one provider network, and a broad range would turn the exception into general container egress.

Applies to: `scripts/tailnet_firewall.py`, `scripts/tailnet_management.py`.

#### Candidates are parsed by the real nft in a private network namespace

The foundation validates a candidate ruleset with the real `nft` parser under `unshare --net`, with no shell: it loads the candidate in a private network namespace and lists the result. The real parser and kernel see the whole candidate, and host policy does not change.

Applies to: `scripts/tailnet_firewall.py`.

#### Only the pristine package conffile is adopted

When the ruleset has no owned tables, `/etc/nftables.conf` is adopted only when its digest equals the original nftables package conffile digest from `dpkg-query`, no fragment exists and `nftables.service` is inactive and disabled. Package installation is inert and can leave that file. A hand-edited file is never adopted.

Applies to: `scripts/tailnet_firewall.py`.

#### The snapshot text must round-trip before arming

The foundation parses the listed ruleset text again, and the result must equal the effective policy before the transaction is armed. Rollback replays this text. If it does not round-trip exactly, rollback cannot restore the original policy.

Applies to: `scripts/tailnet_firewall.py`.

#### Only the observed package load is reconciled after service start

After `nftables.service` is enabled and started, a ruleset that differs from the expected one is reconciled only when it equals the parsed candidate file load. Any other difference refuses with `bootstrap-firewall-service-load-drift`. An inactive service can load a canonical conffile that contains `flush ruleset`. Only that exact load is reconciled, never an arbitrary concurrent rule change.

Applies to: `scripts/tailnet_firewall.py`.

#### Restore loads the ruleset again after the service state

Restore loads the original effective ruleset, sets the nftables service enable and active state, and then loads the same ruleset again. Stopping nftables flushes owned tables, and starting it can load package defaults. Either action overwrites a ruleset restored earlier. The early boot phase changes no service state and loads the ruleset once.

Applies to: `scripts/tailnet_firewall.py`.

### Tailnet management journal and recovery

- **The journal size check reserves room for the largest confirmation.** Before access changes, the size check includes the largest permitted confirmed node identity: a 128-character ID, the maximal hostname and maximal addresses. Confirmation must fit the same durable size limit. An overflow found only at confirmation would strand the transaction.
- **An idempotent transition still syncs the state directory.** When the requested phase is already recorded, the module syncs the state directory again before it returns. An earlier directory sync can have failed after the rename.
- **The canonical receipt is the only commit authority.** A failed confirmation write removes its temporary file best effort and raises `tailnet-recovery-confirm-uncertain`, never a definite failure, because the receipt can already be published. After a successful write, confirmation runs recovery, which reads the canonical receipt again, and reports uncertainty unless that receipt is confirmed. Only that receipt shows whether the commit happened.
- **Recovery logs out only an owned identity.** Before it logs out a `Running` daemon, recovery checks that the identity carries the transaction hostname `vpn-enroll-<nonce>`. That random hostname survives a crash immediately after login, before the controller records the node ID. A foreign identity is never logged out.
- **Firewall restoration replays on every recovery boot.** The early boot phase restores the firewall even when the journal already records `firewall_restored`. A second reboot can start with an empty kernel ruleset and the journal still in that phase.
- **The auth key format admits the Tailnet Lock suffix.** The key pattern accepts an optional `--TL<base64>-<base64>` suffix in the standard base64 alphabet. That suffix is the Tailnet Lock wrapping of a pre-signed key, and a refusal would reject valid keys on a locked Tailnet.

Applies to: `scripts/tailnet_management.py`.

## Consequences

A change to these scripts must keep these properties:

- Diagnostics from the secrets spot check name fields and categories only. A new check that formats a value leaks a secret into logs.
- Timeouts, the lease and the candidate ceiling stay derived from the bounded path and the frame size. Raise a timeout, a stage count or the frame size, and the lease, the ceiling and every literal copy must change together with their tests. A lease that is too short expires during a legitimate rollback.
- Cleanup never replaces the primary error. A controller that reports a cleanup error instead hides the actionable failure.
- Authority stays with durable receipts, held locks and proven handshakes, never with a socket path, a response delivery or a temporary file. Removing a re-read under the provider lock lets an expired lease reach the provider.
- The provider token stays in the executor environment. Adding it to a receipt, an argv or the socket protocol discloses it.
- Firewall transactions restore by exact replay in a fixed order and adopt only pristine package state. A best-effort or reordered restore can leave a node without its original policy.
- The staging recovery child keeps its exit-code contract. A child that unwinds normally after parent loss runs the bootstrap rollback path and corrupts the exercise.

## Alternatives considered

- Arming the executor when its socket path exists was rejected: the path can belong to another controller or a stale daemon.
- Inserting the legacy bootstrap SSH rules before existing controls was rejected: it bypasses them.
- Decoding `/proc/net` addresses in network byte order was rejected: it reverses addresses on little-endian hosts.
- For the other decisions, the removed comments recorded no alternatives.

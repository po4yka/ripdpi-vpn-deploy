# transports/resolved-destination-boundary Specification

Covers: `scripts/transport_destination_policy.py`, `scripts/transport_egress_*.py`, `ansible/roles/transport-egress/files/*.py`, `ansible/roles/naive/templates/caddy-naive.service.j2`, `ansible/roles/snell/templates/snell.service.j2`

## Purpose
Define observable guarantees for resolved destination isolation in P0, P1 and Hysteria2 across accepted inputs, successful operation, failure and retained authority, and the own-address boundary of the transports that dial without the normalizer.
Preserve that isolation while failing over TCP connection attempts across one immutable admitted DNS snapshot under a shared deadline, without replaying application bytes.
## Requirements
### Requirement: REQ-PROTO-RDB-POLICY — Complete recipient address isolation

Every authenticated P0, P1 and Hysteria2 recipient-selected destination MUST be checked against the same documented IPv4 and IPv6 isolation policy before any connection or packet is sent. Literal address and domain representations MUST have equivalent outcomes.

The supervisor MUST match the entire SOCKS endpoint and account to the selected gateway. It MUST refuse a mix of flat and nested settings.

#### Scenario: Public forwarding completes

- **WHEN** a synthetic authorized client requests controlled public TCP and supported UDP destinations by address and name
- **THEN** the exact pinned runtime completes the expected response without changing the destination authority

#### Scenario: Private representations are denied

- **WHEN** an authorized client selects loopback, private, link-local or unspecified destinations by literal address or a controlled hostname
- **THEN** no forbidden destination receives a connection or packet and the client gets a bounded failure

### Requirement: REQ-PROTO-RDB-DIAL — Resolution and dialing share the validated address

The address actually used for each dial, retry or UDP destination MUST remain inside the evaluated admissible set. Mixed answers and later resolution changes MUST NOT authorize a private address after an earlier public verdict.

#### Scenario: Mixed answer retains public capability

- **WHEN** the controlled resolver returns both an admissible public address and a forbidden private address
- **THEN** only an admissible address may be contacted and successful public forwarding remains possible

#### Scenario: New UDP domains retain both address families

- **WHEN** one authenticated UDP association changes between distinct public IPv4-only and IPv6-only names, with denied names between successful requests
- **THEN** every named packet resolves to an admitted canonical literal and public completion remains possible in both families
- **AND** IPv4-mapped representations receive the same normalized policy outcome

#### Scenario: Named UDP streams retain their validated binding

- **WHEN** an association repeats a canonical name and port whose admitted literal remains bound
- **THEN** each packet rechecks that literal and forwards exactly once without a fresh DNS transaction for every packet
- **AND** DNS changing to a private answer cannot redirect the existing binding to private space
- **AND** a fresh association or target binding resolves and rejects the private answer

#### Scenario: Accepted active streams outlive five minutes

- **WHEN** accepted TCP and UDP traffic remains active beyond five minutes
- **THEN** forwarding continues within bounded connection and work limits
- **AND** only accepted traffic refreshes the configured idle timer

#### Scenario: Closed UDP associations cannot contaminate new recipients

- **WHEN** delayed frontend or upstream packets from a retired SOCKS relay association continue after its control closes
- **THEN** both socket tuples remain quarantined until the required continuous quiet interval
- **AND** no delayed packet reaches a later association, including one requesting the same destination
- **AND** resource exhaustion produces bounded refusal without forced tuple reuse

#### Scenario: Paired processes recover after normalizer loss

- **WHEN** the normalizer process dies and loses its in-memory association state
- **THEN** both old gateway generations stop before any new association is admitted
- **AND** enabled owned frontends recover automatically after the accepted guarded generation is ready

#### Scenario: Answer changes before retry

- **WHEN** a public answer becomes private between evaluation, retry or reconnection
- **THEN** the new address is re-evaluated or the validated address remains bound; forbidden traffic is never emitted

### Requirement: REQ-PROTO-RDB-PLUMBING — Preserve trusted resolver and adapter plumbing

Destination isolation MUST preserve the documented resolver and trusted adapter paths without permitting recipients to select local management services. Rules and exceptions MUST be explicit, typed and restricted to their owning internal path.

#### Scenario: Intended adapter path succeeds

- **WHEN** a supported direct or WARP-backed profile requests a public endpoint using its normal DNS path
- **THEN** the authorized internal plumbing works and the final public request completes

#### Scenario: Recipient selects an internal service

- **WHEN** the same recipient directly names an internal resolver or management socket as its destination
- **THEN** the direct recipient request is denied while unrelated public forwarding remains usable

#### Scenario: Recipient DNS preserves the guarded destination authority

- **WHEN** a recipient requests TCP or UDP DNS at a public authority, including non-address records
- **THEN** the requested authority receives the request through the same guarded destination path
- **AND** private-only DNS destinations fail while mixed answers retain admissible public capability
- **AND** engine DNS remains a distinct trusted path without a recipient-selectable local resolver bypass

#### Scenario: Owned public management addresses remain isolated

- **WHEN** a recipient selects this node's public or floating endpoint at an effective SSH, recovery or control port
- **THEN** management receives no connection or packet
- **AND** remote public SSH and the node's public web paths remain available

#### Scenario: Late packet rewriting cannot bypass isolation

- **WHEN** an admitted OUTPUT rule rewrites a public destination to a forbidden address after earlier ACCEPT verdicts
- **THEN** final policy rejects the TCP/UDP packet before the forbidden receiver observes it
- **AND** unsupported later mutation or offload authority refuses activation

#### Scenario: WARP TCP and UDP retain the isolation boundary

- **WHEN** the supported WARP path carries public TCP or UDP, including a changed destination inside one UDP association
- **THEN** the isolated gateway applies the same final address policy and only the verified owned tunnel carries admissible recipient packets
- **AND** losing the tunnel produces bounded failure without plaintext underlay fallback
- **AND** owned kernel/runtime fixtures remain distinct from separately authorized actual vendor acceptance

### Requirement: REQ-PROTO-RDB-FAILURE — Fail safely and preserve private evidence

Malformed policy, unavailable resolution or unsupported runtime semantics MUST refuse before live policy activation. Failure and rollback MUST preserve the last accepted runtime and emit only categorical, bounded diagnostics without credential values.

#### Scenario: Invalid candidate preserves accepted policy

- **WHEN** a candidate isolation configuration fails its exact pinned parser or positive capability check
- **THEN** the accepted configuration remains usable and no weaker fallback is activated

#### Scenario: Failure diagnostics stay private

- **WHEN** synthetic secret-bearing configuration or resolver failure reaches validation and runtime tests
- **THEN** captured output contains no credential material and public capability resumes after accepted rollback

#### Scenario: Running identities retain packet guard authority

- **WHEN** a systemd override runs a protected gateway or frontend with a different process UID
- **THEN** actual process UID validation refuses generation admission and stops the owned invalid process
- **AND** a correctly configured dedicated identity retains public TCP and UDP completion

#### Scenario: Reboot restores guard before recipient admission

- **WHEN** a stopped accepted generation loses its ephemeral owned kernel table
- **THEN** its controller restores and verifies only the accepted policy before starting any gateway or frontend
- **AND** unsupported foreign hook or offload state remains a bounded refusal

#### Scenario: First upgrade never retains an unguarded fallback

- **WHEN** selected legacy frontend units exist without a guarded accepted receipt
- **THEN** candidate publication first stops and disables those exact owned units
- **AND** a failed unaccepted candidate cannot restore their boot activation as an unsafe fallback

#### Scenario: Newly added WARP failure retires isolated vendor authority

- **WHEN** adding WARP fails and the accepted snapshot contains no WARP gateway
- **THEN** the owned candidate vendor and namespace are retired before removing their isolation files
- **AND** the vendor remains masked and disabled while registration state and unrelated resources remain intact

#### Scenario: Protected site failure restores matching ingress and egress

- **WHEN** protected ingress publication succeeds but a later protected frontend stage or shared activation fails
- **THEN** the private compensation restores and validates the previous ingress files, TLS authority, links and owner receipts before resuming the accepted egress/frontend configuration
- **AND** no unrelated role runs while a protected transaction remains open

#### Scenario: Watchdog recovery retains healthy mapping processes

- **WHEN** the watchdog requests recovery for one admitted protected frontend
- **THEN** the running root controller replaces only that frontend and acknowledges its admitted new PID within a shared deadline
- **AND** normalizer, gateways and the other frontend keep their PIDs; unexpected authority drift refuses that acknowledgement and retains guarded full recovery
- **AND** the watchdog's finite service deadline covers every enabled protected request at the supported maximum timeout

### Requirement: REQ-PROTO-RDB-CAPACITY — Full pools serve newcomers

The normalizer MUST keep its configured connection and association ceilings without refusing a new recipient request only because older requests hold every place. When a pool is full, admission MUST shut down the least recently active request in that pool, in any phase, and serve the newcomer. Only a request that has passed frontend authentication MAY displace another; requests that have not yet authenticated hold a separate fixed bound and displace nobody. The number of requests that are still closing MUST be bounded; at that bound admission is refused until one of them has closed. The service task and descriptor limits MUST include both bounds, and a worker that cannot start MUST return its place without stopping the service. Each UDP relay socket MUST request a receive buffer of 256 KiB, so that a burst that arrives between two turns of the relay loop is kept, and the full association ceiling stays inside a known memory bound.

Name lookups MUST NOT be a narrower shared limit than the connection ceiling. An admitted request MUST hold at most one lookup place, and the generated configuration MUST give the resolver at least as many places as there are connection places. A lookup that a closed, displaced or expired request leaves behind keeps its place until the resolver answers. When such lookups hold every place, the normalizer MUST replace only the resolver process with the oldest lookup and serve the new request. The service task limit MUST include the lookup places.

#### Scenario: Held connections cannot lock out a new request

- **WHEN** every connection place is held and one held stream has been silent longer than the others
- **THEN** a new authenticated request completes and only the silent stream closes
- **AND** the remaining streams keep relaying and the pool returns to its ceiling

#### Scenario: A request that is still connecting can be displaced

- **WHEN** the least recently active request is still waiting for its upstream connection
- **THEN** its client and upstream controls close within the polling interval and its place returns

#### Scenario: Eviction pressure stays bounded

- **WHEN** the number of requests that are still closing reaches the fixed bound
- **THEN** a further request is refused and no held request is closed for it

#### Scenario: A packet burst waits for the relay

- **WHEN** 64 datagrams with a payload of 1350 bytes arrive at a relay socket before the relay reads it
- **THEN** the relay reads all 64 datagrams

#### Scenario: Unanswered names cannot delay other names

- **WHEN** one recipient holds all lookup places but one with names that get no answer
- **THEN** a lookup of an answered name completes at once and no resolver process is replaced

Test: `tests/unit/test_transport_destination_boundary.py::test_unanswered_lookups_leave_places_for_other_recipients`

#### Scenario: A full resolver serves a new name

- **WHEN** unanswered lookups hold every lookup place
- **THEN** only the resolver process with the oldest lookup is replaced, its requests get a bounded failure, and the new name resolves

Test: `tests/unit/test_transport_destination_boundary.py::test_full_resolver_replaces_only_the_process_with_the_oldest_lookup`

#### Scenario: A resolver process cannot start

- **WHEN** a replacement resolver process or its reader cannot start while another resolver process has a free place
- **THEN** the name resolves through the running process, no unread process stays behind, and the next lookup tries the replacement again

Test: `tests/unit/test_transport_destination_boundary.py::test_failed_resolver_start_leaves_the_other_process_in_service`

### Requirement: REQ-PROTO-RDB-DIRECT — Direct-dialing transports cannot reach hidden local listeners

A recipient transport that dials destinations without the normalizer (Naive, Snell) MUST NOT originate a connection to an address of its own node, except to loopback and to a port in the public listener contract. The guard MUST be active before the service accepts a recipient, and the service MUST NOT start without it.

#### Scenario: Own address reaches only published ports

- **WHEN** the service identity connects to a non-loopback address of the node
- **THEN** a port in the public listener contract answers and every other port, including the SSH port, receives no packet
- **AND** a client on a local address still receives replies from the service's own listener

#### Scenario: Missing guard refuses the start

- **WHEN** the guard table cannot be loaded
- **THEN** the unit fails before the service process starts

### Requirement: REQ-PROTO-RDB-FAILOVER — Bounded TCP candidate connection
A named TCP request MUST use one immutable, deduplicated, policy-admitted DNS
snapshot.

#### Scenario: Bound candidate ordering and every connection attempt
- **WHEN** a named TCP request attempts admitted destination candidates
- **THEN** Candidate order MUST be deterministic and interleave IPv4 and IPv6
  while retaining IPv4 as the first family. At most eight candidates and at most
  two simultaneous gateway controls MUST be attempted under one connect deadline;
  starting a later attempt MUST NOT reset that deadline. Per-attempt expiry MUST
  allow later admitted candidates to run when both active controls stall. The next candidate MUST
  be eligible after 250 milliseconds or an earlier attempt failure. Only canonical
  literals admitted by the current policy MAY be sent to the fixed native gateway.

#### Scenario: Stalled first IPv4 retains IPv6 capability

- **WHEN** the first admitted IPv4 gateway CONNECT stalls and a second admitted IPv6 destination is reachable
- **THEN** the normalizer establishes the IPv6 path within the shared deadline and forwards the exact application response
- **AND** the losing gateway control closes without receiving application bytes

#### Scenario: Another A record completes after refusal

- **WHEN** the first admitted IPv4 destination refuses and a later admitted IPv4 destination accepts
- **THEN** the request completes through the later destination without a second DNS lookup

#### Scenario: Two stalled controls do not starve a later address

- **WHEN** the first two gateway CONNECTs stall and a third admitted destination accepts
- **THEN** bounded per-attempt expiry frees a slot and the third destination completes within the original overall deadline

#### Scenario: Every attempted address remains admitted

- **WHEN** DNS returns private addresses, duplicate or mapped forms, and admitted public addresses then changes before another attempt
- **THEN** only normalized members of the original admitted snapshot are attempted and denied addresses receive no gateway request
- **AND** current policy is checked again before each literal is dispatched

#### Scenario: Exhaustion remains bounded

- **WHEN** every candidate stalls or fails, including an answer with more than eight admitted addresses
- **THEN** at most eight attempts and two simultaneous controls occur and the request fails within one connect deadline
- **AND** every attempted control closes and request capacity is restored

### Requirement: REQ-PROTO-RDB-COMMIT — One winning TCP stream without replay
The normalizer MUST select one successful gateway CONNECT before acknowledging
success to the recipient or forwarding application bytes.

#### Scenario: Commit one stream and preserve UDP semantics
- **WHEN** the normalizer selects a winner or a request fails or is cancelled
- **THEN** It MUST close all
  other candidate controls before beginning the existing relay. Once a winner is
  selected, any recipient, gateway or relay failure MUST terminate that stream
  without starting another candidate or replaying application bytes. Cancellation
  and process stop MUST reclaim all candidate sockets and existing request slots.
  UDP associations MUST retain their existing single-literal binding and one-send
  semantics; TCP failover MUST NOT introduce datagram retries.

#### Scenario: Winner failure never retries

- **WHEN** a selected destination receives application bytes and then closes or the recipient disconnects
- **THEN** no other destination receives those bytes and no additional CONNECT is attempted

#### Scenario: Pipelined application bytes wait for the winner

- **WHEN** the recipient sends application bytes together with its SOCKS request while two candidates race
- **THEN** those bytes reach only the committed winning destination exactly once

#### Scenario: Losing or canceled controls are reclaimed

- **WHEN** a candidate closes abruptly, another candidate wins, the recipient disconnects before a winner, or the normalizer stops
- **THEN** all losing or canceled sockets close and the worker and connection capacity return to their prior idle state

#### Scenario: UDP remains pinned

- **WHEN** a named UDP request has multiple admissible answers
- **THEN** the association selects one literal, forwards each datagram once and preserves the existing policy recheck and tuple quarantine

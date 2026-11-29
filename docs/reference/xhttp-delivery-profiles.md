# Direct XHTTP delivery profiles

> **Status:** Current · **Type:** reference · **Tier:** — · **Reviewed:** 2026-11-02

The primary endpoint retains its existing tag. Enabling `nginx_xhttp.fallback_enabled` in the host profile also exports a separately selectable alternate endpoint using `nginx_xhttp_fallback_port`. Its TLS SNI and HTTP host come from `fallback_server_name`, or the primary hostname when omitted. A distinct hostname requires its own admitted certificate/key pair. Nginx and provider/firewall listener ownership remain unchanged.

| Output | XHTTP modes | Tuning | Selection |
|---|---|---|---|
| Official sing-box | none | none | supported P0/P2 only |
| RIPDPI | auto, stream-up | bounded-pool | primary and enabled alternate nodes |
| Native Xray v26.10.31 | auto, packet-up, stream-up | bounded-pool | one loopback SOCKS listener per endpoint |

`make emit-xray CLIENT=<name>` uses the same selected-device materializer as bundle emission. This isolated Make entry point accepts literal `HOSTS`, `COHORTS`, `SOPS_FILE`/`SOPS_FILES` or explicit `SECRETS_FILE` inputs and does not load `.fleet.mk`. It produces native P1-only JSON, with consecutive SOCKS ports from 1080 in host order (primary, then its alternate). Inbound/outbound tags identify each endpoint. Each inbound has one exact route; unmatched traffic hits blackhole. It does not open a public client listener or change established sessions. Existing subscription/bundle formats retain their explicit formats. Treat native JSON as private credentials: capture only into a new owner-private file in an owner-controlled directory, then run the exact engine's `xray run -test -config <private-file>` before adopting it. Do not log it or pass it as a command-line value. Local port conflicts must be resolved before startup.

Optional secret input (omit it to keep upstream defaults):

```yaml
xray:
  xhttp_mode: stream-up
  xhttp_tuning:
    profile: bounded-pool
    max_connections: 2
```

The admitted bound is integer connections 1–4, with mode `stream-up`. Both fields are required, unknown fields refuse, and only v26.10.31 is qualified. The native outbound receives `maxConnections` and fixed zero (unlimited reuse) for `hMaxRequestTimes`, `hMaxReusableSecs` and `cMaxReuseTimes`. Short request/age rotation was rejected in the actual runtime: retiring a pool drops its manager reference without immediately closing its sockets (43 live connections were observed for a nominal two-element pool). Positive retirement limits therefore refuse rather than claiming a hard connection bound. These are outbound pool controls; the server inbound receives the shared mode only. No arbitrary JSON, mode downgrade, request-bound omission or RIPDPI importer loss is accepted. The optional profile is disabled by omission and is not automatically promoted to production. Changing server mode requires redistributing matching recipient profiles before activation; use the accepted baseline and its original profiles for rollback.

Connection lifetime (2026-11): do not treat unlimited reuse of a few TCP carriers as a mitigation for the post-handshake cut seen on one filtered mobile segment, where a flow went silent after about one TLS record and short connections passed. Bounded-pool keeps `maxConnections` small and reuse unlimited, which concentrates bytes on long connections; if the cut is a per-connection counter, that is the worst shape. Retiring carriers by request count or age (`hMaxRequestTimes`, `hMaxReusableSecs`, `cMaxReuseTimes`) is not offered. This is a blocker: retired Xray HTTP clients keep their sockets until the idle timeout, so bounded rotation does not bound live connections, and RIPDPI socket retirement is a client behaviour this repository cannot set. Bytes per connection and connection lifetime are test properties for each XHTTP profile.

Client requirement for bounded rotation: when a carrier reaches its request, age or byte budget, the client must stop new requests on it and close its socket at once, so that live TCP carriers never exceed `max_connections`. Both the Xray client and the RIPDPI runtime must do this before positive retirement limits can be admitted. The server side needs no change: the inbound receives only the shared mode, so it accepts carriers that rotate. `make transport-activation-check` lists this requirement as the `client:` item of `bounded-xhttp-pool`.

RIPDPI receives the same complete `transport.xmux` object. Install the paired client with bounded-pool import and runtime support before distributing tuned bundles; older clients can lose these fields. The client retains the limit through storage and shares one pool across sessions for each endpoint backend. The primary and alternate have separate pools. This is a bound on each endpoint's TCP carriers, not a limit on logical streams or all client traffic.

With an explicit payload-failover policy, keep direct XHTTP endpoints in the selector alongside UDP candidates. After active Hysteria2 payload failure, the paired client checks TCP reserves first. Recovery still requires verified response bytes, the configured thresholds and cooldown. A HEAD response does not qualify the reserve. All-candidate failure retains the encrypted selection. Endpoints on the same address do not survive an address-wide block; use separate nodes when that failure must be covered. The policy remains disabled by omission.

`make test-xhttp-delivery-matrix` runs the complete endpoint suite in an owned isolated Linux root lab. Real native processes exercise both configured TLS ports, distinct SNI, wrong credentials/certificate, primary outage, guarded destination rejection and rejected-candidate preservation. Each admitted mode proves untuned transfer. For stream-up the matrix compares default pools to bounded pooling, transfers exactly 1 MiB in each direction, waits through an idle interval, restarts the client process, applies the same 2 ms / 20 Mbit namespace-only constraint to both profiles, and restores baseline. Acceptance requires exact echoed bytes, at least 0.02 MiB/s, median echo latency at most 2 seconds, candidate throughput at least 10% of the corresponding baseline, client RSS at most 256 MiB, and live frontend connections no greater than the configured pool bound. The matrix exercises pool bounds 1, 2 and 4. This is a bounded local regression bar, not a performance recommendation or a long-duration capacity claim.

Liveness probes every emitted variant independently. Join its `variants[].variant` index to `public_profiles` for that protocol: the map records `endpoint`, `server`, `port`, TLS identity, mode and optional tuning without device credentials. A successful alternate can establish P1 availability, while the primary variant remains failed; it never establishes primary health. No automatic fingerprint rotation or session interruption is introduced.

The feature's acceptance categories `staging` and `client` refer to the disconnected local runtime harness and pinned native fixture process. They do not prove an external staging soak or physical client acceptance. The producer code is now included in deployed core source; the [4 November deployment snapshot](deployment-status.md#transport-activation) records these options as disabled. A code deployment does not establish tuned recipient adoption or payload failover on a device. Activation still requires the paired client, owned controls and exact-path acceptance. Stable production pins, classical P0 and [PQE HOLD](../decisions/0006-pq-reality-adoption.md) remain unchanged.

# 0025 — Operator script validation, probe and cleanup decisions

> **Status:** Current · **Type:** decision · **Tier:** —

Status: Accepted — 2026-12-04

## Context

The operator scripts under `scripts/` validate transport, secrets, ops-repository and extra-vars inputs, probe protocol liveness, watch the warm spare, guard Vultr staging cleanup, wait for public DNS and report checkout state. Some of their non-obvious choices were recorded only as source comments. The comment ban removed those comments. This record keeps the decisions that no other document holds. Subsystem notes that already exist stay in [the scripts design notes](../../scripts/DESIGN-NOTES.md) and are not repeated here.

## Decision

### Transport and bundle validation

#### The alternate XHTTP bundle tag uses an underscore marker

An internal tag that ends in `:alternate` becomes `p1-xhttp-_alternate-<rest>` in the bundle. After the `p1-xhttp-` prefix a primary tag continues with the host, which starts with the provider name, and a provider name cannot start with an underscore, so a primary tag and an alternate tag cannot collide.

Applies to: `scripts/transport_semantics.py` (`xhttp_bundle_tag`).

#### Relationship checks apply only to the parts a caller supplies

Relationship validators check only the sections that the document carries. Structure is the job of the JSON schemas.

- The XHTTP endpoint check runs only when the document or the context has `nginx_xhttp`. Partial callers without a frontend keep path-only admission.
- The duplicate UUID authentication check skips a client without a well-formed UUID. The schema owns UUID structure, and relationship-only callers can omit the field.
- The bundle validator returns no endpoint-reference or Hysteria port-hopping errors for a bare `ripdpi` object. A standalone extension has no outbounds to resolve references against, and the CLI also validates standalone extensions.

Applies to: `scripts/transport_semantics.py` (`xhttp_errors`, `cohort_errors`), `scripts/validate-bundle.py` (`_endpoint_ref_errors`, `_hysteria_hopping_errors`).

### Secrets and ops-repository validation

#### Mixed hybrid and classical age recipients are a finding

A `config/.sops.yaml` rule or a SOPS document whose age recipients mix `age1pq1` hybrid recipients with classical recipients is reported. A classical recipient beside a hybrid one keeps every document decryptable by the classical identity, so the post-quantum protection has no effect.

Applies to: `scripts/validate-ops-repo.py` (`mixed`, `policy_recipients`, `check_structured`).

#### YAML parse errors print only the line and column

On a YAML parse error the secrets validator prints only the line and column from `problem_mark`. The PyYAML exception text contains source excerpts of the decrypted input, so printing it can expose secret values.

Applies to: `scripts/validate-secrets.py` (`main`).

#### Device operation records keep the XHTTP path length they were written with

`minLength` errors on `device_operations[...].xray.xhttp_path` are dropped. A device operation record keeps each document as it was written. The XHTTP path minimum is newer than those records, so it applies to the current path only.

Applies to: `scripts/validate-secrets.py` (schema error filter).

#### The tfvars preview diff accepts only printable ASCII, tab and LF

The preview classifier refuses tfvars bytes outside printable ASCII, tab and LF, and splits lines on LF only. Other separators (CR, vertical tab, U+2028) can make this parser and HCL disagree on line boundaries, so a value change could hide a second assignment.

Applies to: `scripts/validate-ops-environments.py` (`tfvars_toggles`).

#### Workflow triggers are read from `on` or `True`

The classifier reads workflow triggers from the `on` key or from the boolean key `True`. PyYAML follows YAML 1.1 and reads a bare `on` key as boolean true.

Applies to: `scripts/validate-ops-environments.py` (`triggers`).

### Deployment extra vars

#### Liveness-sentinel AWG inputs are one complete set

The controller-side AWG source bundles, the vendor archive and their SHA-256 digests for the `liveness-sentinel` role are accepted only together, and each file must match its digest. A partial set would build the sentinel from unverified or mismatched sources.

Applies to: `scripts/validate-ansible-extra-vars.py` (`LIVENESS_SENTINEL_AWG_FILES`).

#### Tailnet approved sources come from the operator deploy

The tracked `tailnet_management.approved_sources` list is empty. An operator deploy supplies the exact reviewed sources as extra vars, and the validator admits only that key under `tailnet_management`. Approved controller addresses are operator-private and must not be committed.

Applies to: `scripts/validate-ansible-extra-vars.py`, `ansible/group_vars/all.yml`.

### Firewall address families

#### Only public listener accepts may carry an address-family predicate

The live verifier records `nfproto_restricted` for each accepted rule and accepts a family predicate only on a public listener accept. A family predicate on another rule would silently narrow non-listener policy. The Vultr cleanup guard requires a public listener rule in at least one of v4 or v6, not both, because a single-family listener binds a rule in one family only.

Applies to: `scripts/verify-public-listeners.py`, `scripts/vultr-staging-cleanup-guard.py` (state firewall rule validation).

### Protocol liveness probe

#### Temporary files are private mkstemp files

The engine log and the bulk upload body are created per run with `tempfile.mkstemp`, never at a fixed path. A predictable name in a world-writable directory lets a local user plant a symlink that this possibly root-run writer would follow. Every curl, including the ones inside the AWG namespace, runs as the same user, so the private body file is readable by all probes and by no other user.

Applies to: `scripts/vpn-protocol-liveness.py` (`probe_runtime_profiles`, `main`).

#### An authentication verdict needs positive log evidence

A probe result becomes an authentication error only when diagnostic text positively matches `AUTH_ERROR`.

- When curl's stderr is classified, lines that start with a curl verbose trace prefix (`* `, `> `, `< `, `{ `, `} `) are removed before the match, because certificate `Authority` text in those lines matches `auth`.
- Blocked verdicts of an engine profile become authentication errors only when the engine log matches. When the engine log cannot be read, they stay network results. Loss of diagnostics must not create an authentication claim.

Applies to: `scripts/vpn-protocol-liveness.py` (`CURL_TRACE_PREFIXES`, `AUTH_ERROR`, `classify_curl`, `probe_runtime_profiles`).

#### Probes never inherit an ambient proxy

SOCKS probes pass `--noproxy ''`, so `NO_PROXY` cannot send the request around the SOCKS client. Other probes, including the AWG namespace probe, pass `--proxy '' --noproxy '*'`. An AWG namespace must use its own route, and a SOCKS request that honours a `NO_PROXY` bypass tests the direct path instead of the profile.

Applies to: `scripts/vpn-protocol-liveness.py` (curl command construction).

#### AWG probe cleanup removes only what the probe owns

- Namespace existence is checked with `lexists` on `/run/netns/<generated name>`, never by listing namespaces. iproute2's `/var/run/netns` resolves to `/run/netns` on managed hosts, and ownership must never be inferred from a list that can include foreign namespaces.
- `namespace_attempted` is set before `ip netns add`, and cleanup removes the namespace when it exists even if `created` was never set. A timeout or signal can interrupt `ip` after it created its mount. The probe first verified that the unguessable name was absent, so a namespace with that name afterwards belongs to the probe.
- When the per-namespace resolver directory already exists, `resolver_creation_attempted` is reset, so cleanup does not delete a directory that the probe did not create.
- Cleanup checks that the AWG interface still exists before it deletes it. Stopping the foreground TUN owner can already remove the interface, and a failed delete must not count as a cleanup failure then.

Applies to: `scripts/vpn-protocol-liveness.py` (`namespace_exists`, `probe_awg`).

### Vultr staging cleanup guard

#### A failed pending-file removal is left to recovery

When publication aborts and the tombstone removal of the pending journal file fails, the `GuardError` is suppressed and the original exception is raised. A process crash can leave a complete, unreferenced pending file anyway. Recovery discards only that exact private inode before any mutation, so a failed best-effort removal leaves a recoverable state.

Applies to: `scripts/vultr-staging-cleanup-guard.py` (journal publication).

#### A failed reservation publish rolls back the evidence inode

When the reservation file cannot be published, the evidence file that the same call created is removed by its exact inode through a tombstone rename. The reservation file is the durable ownership proof. Evidence without it is unrecoverable and turns every later reservation into a permanent `EEXIST` refusal.

Applies to: `scripts/vultr-staging-cleanup-guard.py` (evidence reservation).

#### Prefix recovery applies only to reserved evidence

Recovery releases evidence only when it is unparseable or `reserved` and either its bytes, with those of the reservation file, are a prefix of the expected initial reserved pair, or it is the complete reserved document without a reservation file. Evidence with a later lifecycle status is never released this way and stands on its own. Terraform apply legitimately replaces or removes the originally bound state, so later receipts cannot be derived from it again.

Applies to: `scripts/vultr-staging-cleanup-guard.py` (`recover_reserved_evidence`).

#### The bound plan identity is checked last before the apply transition

The identity and digest of the bound binary plan are read again immediately before the state transition that the operator surrounds with Terraform apply. This final check closes the window between authorization and apply. An earlier check would allow a swapped plan.

Applies to: `scripts/vultr-staging-cleanup-guard.py` (pre-apply authorization).

#### The absence time is read after every provider response

The observed absence time is read from the clock once every provider endpoint has answered 404, not taken from the initial `now`. `now` is only the initial validation instant, and an absence receipt must not claim a time before the provider confirmed it. Deterministic callers inject `clock` as well as `now`, so tests control the post-response timestamp.

Applies to: `scripts/vultr-staging-cleanup-guard.py` (`verify_vultr_absence`).

### Public DNS wait

#### DNSSEC metadata rows are ignored

DoH answer rows of type 46 (RRSIG), 47 (NSEC) and 50 (NSEC3) are skipped. Any other type except the queried family and CNAME is refused. DNSSEC metadata adds no address authority, so it must not count as an address or cause a refusal.

Applies to: `scripts/wait-public-tls-dns.py` (`addresses`).

#### Public resolver queries bypass proxies

DoH queries use an opener with an empty `ProxyHandler` and refuse redirects. These are public observations. Operator API proxies and credentials must not take part in the resolver view that admits a public CA request.

Applies to: `scripts/wait-public-tls-dns.py` (`query`).

### Operator monitors and probe scripts

#### Warm-spare promotion requires the workstation's one-time password

The watcher checks blue TCP/443 reachability from the operator workstation. After `FAIL_THRESHOLD` consecutive failures it creates a one-time password, stores it in the private local state directory, and sends an ntfy alert that tells the operator to run `make promote-spare` with it on that workstation. Promotion refuses a value that does not match the stored copy or is older than `OTP_TTL_SECONDS`, and deletes the stored copy after use or expiry. An alert channel cannot promote anything: an attacker who controls the ntfy topic cannot trigger a swap alone, because the promotion runs on the operator workstation and needs the value that the watcher stored there.

Applies to: `scripts/warm-spare-watcher.sh`, `scripts/promote-spare.sh`.

#### A state read failure is not a reachability failure

When the blue service address cannot be read, or is not IPv4, the failure streak stays unchanged and the run exits 1. The operator is notified once per episode through the `blue-state-read-failed` marker, which the next good read removes. A failed state read says nothing about blue reachability, so it must not advance toward promotion, but the operator must know that blue is not watched. `terraform-env.sh` also refuses a missing provider root.

Applies to: `scripts/warm-spare-watcher.sh` (blue address read).

#### The DPI rule-drift canary runs daily from a filtered vantage

The canary runs probes that exercise distinct path-DPI layers, records one verdict per probe and compares the result with the previous day. A difference suggests a filter rule change. It runs daily from cron on a test box inside the filtered cohort. From an unfiltered box the verdicts mostly show baseline reachability, not rule changes. A probe fails when its canary endpoint does not return the expected response shape. The probe set is: plain TLS without uTLS to a TLS-policed endpoint, a 148-byte WireGuard handshake initiation, a DTLS 1.2 ClientHello, VLESS over TLS without REALITY, and a plain HTTPS control request to a baseline site.

Applies to: `scripts/tspu-canary.sh`.

#### Client-side probe scripts use a portable timeout wrapper

`run_timeout` uses `timeout`, then `gtimeout`, and otherwise runs the command without a limit. macOS has no `timeout`; coreutils installs it as `gtimeout`. On Linux the behaviour does not change.

Applies to: `scripts/tspu-canary.sh`, `scripts/warm-spare-watcher.sh`, `scripts/test-tls-policing.sh`, `scripts/idle-cycle-measure.sh`.

### Workspace status

#### Inherited Git environment is removed

All `GIT_*` variables are removed from the child environment, then `GIT_OPTIONAL_LOCKS=0` and `GIT_NO_LAZY_FETCH=1` are set. Inherited Git overrides such as `GIT_DIR` or `GIT_INDEX_FILE` can redirect `git -C` to a different checkout or index.

Applies to: `scripts/workspace-status.py` (`environment`).

#### Git input comes from a temporary file

When a Git call needs input, the input is written to a private temporary file and passed as stdin, not through a pipe. The metadata can exceed both pipe capacities. A blocked stdin write while Git waits for its captured output to drain would deadlock.

Applies to: `scripts/workspace-status.py` (`git`).

## Consequences

A change to these scripts must keep each property above:

- Validators keep secret values out of diagnostics, refuse input that a second parser could read differently, and leave structure checks to the schemas.
- The liveness probe classifies authentication only from positive evidence, never inherits proxy settings, writes only private temporary files, and removes only resources that it can prove it created.
- The cleanup guard keeps its journal recoverable after any crash point and re-checks the bound plan as the last step before apply.
- Warm-spare promotion keeps the local one-time password gate, and an unreadable state never advances toward promotion.

If these are ignored, the results include: secret excerpts in CI logs, a swapped Terraform plan, deletion of a foreign network namespace or directory, false authentication verdicts that hide real blocking, a promotion that an alert channel alone can trigger, or a cleanup guard that refuses every later reservation.

## Alternatives considered

- XHTTP endpoint admission for every caller was rejected: partial callers without a frontend keep path-only admission.
- Listing network namespaces to find the probe's namespace was rejected: the list can contain foreign namespaces.
- An earlier plan identity check was rejected: it leaves a window for a swapped plan before apply.
- Promotion from the ntfy alert alone was rejected: control of the topic would be enough to trigger a swap.

The comments recorded no other alternatives.

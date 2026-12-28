# transports/runtime-acceptance-transaction Specification

Covers: `tests/unit/test_transport_runtime_acceptance_native.py`, `tests/integration/transport_runtime_acceptance/hysteria_probe_startup.py`, `ansible/roles/runtime-release/files/transport_runtime_*.py`, `ansible/roles/runtime-release/files/runtime_release_activate.py`, `ansible/roles/transport-egress/defaults/main.yml`, `ansible/roles/transport-egress/tasks/runtime-*.yml`, `ansible/roles/hysteria/molecule/default/*`

## Purpose
Provide observable, testable guarantees for commit transport runtimes only after complete configuration and readiness acceptance across accepted inputs, successful operation, failure and retained authority.
## Requirements
### Requirement: REQ-PROTO-RTA-CANDIDATE — Validate the complete candidate before selecting it

Transport upgrades MUST stage exact pinned runtime bytes, required assets, configuration and TLS as one complete candidate. Native configuration validation MUST use the staged runtime and asset authority before active runtime links are changed.

The Xray acceptance probe MUST use flat VLESS settings. It MUST preserve the selected identity, port and optional flow.

#### Scenario: Complete candidate is accepted

- **WHEN** a valid exact pinned candidate includes all required assets configuration and TLS
- **THEN** native validation succeeds and the candidate becomes eligible for bounded activation

#### Scenario: Second asset or configuration fails

- **WHEN** a required asset download or native candidate validation fails after binary staging
- **THEN** all active links files and running accepted services remain on the preceding generation

#### Scenario: Hysteria staged startup validates actual runtime

- **WHEN** a Hysteria candidate is validated before live publication
- **THEN** its actual staged binary, TLS and configuration MUST complete bounded isolated startup and authenticated readiness; YAML shape alone is insufficient and cleanup uncertainty refuses activation

### Requirement: REQ-PROTO-RTA-ADOPTION — Commit only observed transport adoption

The accepted generation MUST advance only after the selected process has adopted the complete candidate and authenticated positive protocol traffic succeeds within a deadline. Process activity alone MUST NOT satisfy acceptance.

#### Scenario: New generation forwards authenticated traffic

- **WHEN** candidate activation starts the new Xray or Hysteria2 runtime
- **THEN** the observed runtime identity matches the candidate and a synthetic authenticated request completes

#### Scenario: Active but unusable candidate

- **WHEN** the new service is active but certificate loading listener ownership or authenticated forwarding fails
- **THEN** acceptance refuses and compensation restores the previous accepted authority

### Requirement: REQ-PROTO-RTA-RECOVERY — Restore complete authority and recover interrupted activation

Ordinary failed activation MUST restore exact preceding runtime links required assets private config TLS and relevant unit state. Interrupted publication MUST leave durable bounded recovery intent; unchanged retry MUST reconcile only known owned authority and preserve the prior distinct rollback generation.

A restored generation MUST pass every local check: units, loaded binaries, listeners and generation readiness. When only the external canary request fails, the restore MUST complete and MUST report `canary-unverified`. A new candidate and an unfinished device revocation MUST always pass the canary request. The reason is in [decision 0038](../../decisions/0038-canary-outage-and-restored-generation.md).

#### Scenario: Activation failure restores forwarding

- **WHEN** an accepted generation A is replaced by B and readiness fails
- **THEN** A is restored and passes every local check before rollback is reported complete
- Test: tests/unit/test_transport_runtime_adapter.py::test_restored_generation_still_needs_local_evidence

#### Scenario: Canary outage during a deploy

- **WHEN** B is refused because the canary does not answer and A passes every local check
- **THEN** A keeps serving, no recovery intent remains, and the run reports `canary-unverified`
- Test: tests/unit/test_transport_runtime_acceptance.py::test_canary_outage_restores_the_accepted_generation_and_keeps_it_admitted
- Test: tests/unit/test_transport_runtime_adapter.py::test_restored_generation_needs_no_canary_but_a_candidate_does

#### Scenario: Canary outage before a deploy

- **WHEN** an accepted generation serves users and the next canary answers neither directly nor through a frontend
- **THEN** a deploy, an operator rollback and a geodata refresh refuse with `canary-unreachable` before the transport stops or records anything; a device revocation continues, because the removal of access has priority
- Test: tests/unit/test_transport_runtime_adapter.py::test_stop_is_refused_only_when_no_path_reaches_the_next_canary
- Test: tests/unit/test_transport_runtime_adapter.py::test_canary_check_never_blocks_a_repair_of_a_stopped_transport

#### Scenario: Interrupted B retries unchanged

- **WHEN** the controller dies between publication adoption and receipt commitment and the same desired B is retried
- **THEN** known state rolls forward or compensates under the same lock; a later unchanged B is idempotent and previous still identifies A

### Requirement: REQ-PROTO-RTA-AUTHORITY — Keep predictive and private authority boundaries

Check mode MUST inspect trusted state and report intended work without publishing candidates or starting services. Foreign malformed or unsafe recovery records MUST refuse without destructive cleanup, and all configuration and credential authority MUST stay private in files output and process metadata.

#### Scenario: Fresh and existing predictive run

- **WHEN** a normal or upgrade transaction is evaluated in check mode
- **THEN** no active link credential file receipt or process changes and missing future bytes are reported as unverified

#### Scenario: Foreign recovery state and secret-bearing failure

- **WHEN** a recovery path contains a foreign inode or synthetic credential input causes a failure
- **THEN** foreign bytes remain intact and logs argv and environment expose no credential value

### Requirement: REQ-PROTO-RTA-QUEUE — Preserve historical sender samples across rejected activation
Sender candidate publication MUST preserve the complete single-receiver native queue before any runtime selector changes, under the same publisher lock as stop, publication, readiness and compensation.

#### Scenario: Retain accepted queue authority through compensation
- **WHEN** sender candidate publication proceeds to acceptance or recovery
- **THEN** The private snapshot MUST remain until durable acceptance. Recovery MUST restore bytes and bookkeeping in place before the previous runtime starts, preserving the queue root inode. Working data plus retained snapshot MUST fit the existing 2 GiB admission and filesystem reserve. Foreign authority or unknown queue contents MUST refuse without deletion.

#### Scenario: Failed bind recovers historical samples

- **WHEN** the receiver is offline while a unique sample is queued and a candidate then fails listener readiness
- **THEN** the previous generation restarts with restored queue bytes and the exact historical sample reaches the real authenticated receiver after it returns

#### Scenario: Publisher dies with retained backlog

- **WHEN** the publisher dies during snapshot, publication or restoration
- **THEN** no unattended candidate starts without its live exclusive publisher, and retry reconciles the original snapshot without replacing it with candidate data

#### Scenario: Queue exceeds safe admission

- **WHEN** queue authority, native layout, combined allocation or free-space reserve cannot be proven
- **THEN** activation refuses before publishing selectors and retained samples remain intact

### Requirement: REQ-PROTO-RTA-GATEWAY-ROLLBACK — Roll back every process that executes the pinned release

Operator runtime rollback MUST retarget the frontend and every owned private gateway unit to the verified previous release in one transaction, MUST prove each main process executes that release before reporting success, and MUST restore the complete previous generation when any unit refuses. Every unit file that binds the release path MUST have exactly one publisher.

#### Scenario: Rollback moves frontend and gateways

- **WHEN** an operator rolls back the runtime on a node with both private gateways
- **THEN** `xray.service` and both gateway main processes execute the previous release and a following ordinary deploy with the newer pin succeeds

#### Scenario: Gateway refuses the rollback candidate

- **WHEN** a gateway unit fails readiness on the rollback candidate
- **THEN** all three units return to the previously accepted release and the rollback reports a categorical refusal

### Requirement: REQ-PROTO-RTA-HYSTERIA-SNI — Probe the device TLS name

For supplied PEM, candidate validation and live readiness MUST use the Hysteria device name from protected parameters. Its precedence is server name, ECH inner name, then the primary nginx name. The probe MUST refuse a missing name. The masquerade origin and certificate SAN order MUST NOT select the name. Native ACME retains its own domain.

#### Scenario: A certificate covers several names

- **WHEN** a supplied certificate covers the device name by wildcard and the masquerade uses another site or a file
- **THEN** the client verifies TLS for the device name with certificate checks enabled
- Test: tests/unit/test_udp_node_audit.py::test_supplied_tls_probe_uses_device_name_even_for_wildcard_and_unrelated_origin

#### Scenario: Delayed native startup with a supplied certificate

- **WHEN** the native startup test probes an owned server with a supplied certificate
- **THEN** it passes the device TLS name for startup and the CA, authentication and unavailable-server checks. Only the wrong-name check changes the TLS name. All probes keep certificate verification enabled.
- Test: tests/unit/test_transport_runtime_validation.py::test_native_startup_fixture_does_not_accept_infrastructure_refusals
- Test: tests/unit/test_transport_runtime_acceptance_native.py::test_complete_native_upgrade_and_unchanged_retry_preserve_distinct_previous

#### Scenario: Resume revocation with a supplied certificate

- **WHEN** native validation or device revocation stops and resumes with a supplied Hysteria certificate
- **THEN** the checks use the device TLS name from the protected client parameters. The removed client must connect before revocation and fail after it. The surviving client must still connect. A missing TLS name or a probe setup error cannot prove revocation.
- Test: tests/unit/test_transport_runtime_acceptance_native.py::test_native_revocation_never_restores_credentials_and_exact_resume_converges
- Test: tests/unit/test_transport_runtime_acceptance_native.py::test_hysteria_admission_sigkill_reconciles_exact_validation_lease

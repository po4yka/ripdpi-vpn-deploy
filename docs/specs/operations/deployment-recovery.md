# operations/deployment-recovery Specification

Covers: `scripts/deploy-controller.py`, `scripts/opslib/deploy_inputs.py`, `scripts/recovery_provider.py`, `scripts/recovery_runtime.py`, `terraform/providers/upcloud/outputs.tf`, `scripts/recovery_promotion.py`, `scripts/restore-tf-state.py`, `scripts/backup-tf-state.sh`, `scripts/client_payload.py`

## Purpose
Keep deployment phases ordered and retain complete accepted VPN authority when
candidate publication fails, while preserving exact environment recovery state.
Deliver admitted recipient hopping policies without silent loss or partial
publication.

## Requirements

### Requirement: REQ-DR-ORDER — Run dependent phases in order

Blue-green MUST complete init, plan, apply, dry-run and deploy in dependency order
regardless of inherited Make parallel settings. A failed phase MUST stop later phases.

#### Scenario: Failed check with parallel Make settings

- **WHEN** dry-run fails while inherited Make controls request parallel work
- **THEN** deploy never starts and the command reports failure

### Requirement: REQ-DR-PREDICT — Honor dry-run intent

Blue-green MUST honor both DRY_RUN=1 and --dry-run without private-input access
or infrastructure mutation. Invalid explicit dry-run values MUST refuse.

#### Scenario: Environment-only prediction

- **WHEN** DRY_RUN=1 is set without SSH credentials
- **THEN** the command prints the planned sequence and exits successfully

### Requirement: REQ-DR-UPCLOUD-OUTPUTS — Review the replacement server outputs

The controller MUST check the saved plan against an explicit list of reviewed
UpCloud output names at plan time and again before apply. The list MUST match
the provider root. It MUST include `service_ipv4` and `service_ipv4_addresses`
when the primary address carries client traffic. A computed address can be
unknown at plan time. The change summary MUST omit output values and no-op
entries. Output changes alone MUST still require the approved plan.

#### Scenario: Create or reconcile a replacement

- **WHEN** the root reports a computed service address and an empty service address list
- **THEN** creation can proceed to review, an unchanged plan reports no changes, and an output update remains visible for approval.
- Test: tests/unit/test_recovery_provider.py::test_recovery_outputs_match_the_reviewed_upcloud_root
- Test: tests/unit/test_recovery_provider.py::test_recovery_admits_primary_service_outputs_without_exposing_values
- Test: tests/unit/test_recovery_provider.py::test_output_only_reconciliation_still_requires_saved_plan_apply

#### Scenario: The plan exceeds the replacement scope

- **WHEN** a plan includes an unreviewed output, an unsupported output action or a floating IP resource
- **THEN** review refuses the plan even if the standard service outputs are present.
- Test: tests/unit/test_recovery_provider.py::test_service_outputs_do_not_authorize_other_changes
- Test: tests/unit/test_recovery_provider.py::test_runtime_rechecks_service_outputs_before_applying_saved_plan

### Requirement: REQ-DR-STATE — Bind backups to one exact environment

State retention and documented recovery MUST select only exact provider and
environment backups with complete supported timestamps. Existing valid backup
names MUST remain usable and unrelated backups MUST remain intact.

#### Scenario: Environment names share a prefix

- **WHEN** prod and prod-green backups coexist and prod retention or recovery runs
- **THEN** prod-green backups are neither removed nor selected as prod state

### Requirement: REQ-DR-FIREWALL — Preserve accepted transport policy

Firewall publication MUST remain coherent with its consumers. Failure before a
consumer's acceptance MUST restore the accepted firewall, and a tagged operation
MUST NOT commit unrelated changed AWG policy without its consumer reconciliation.

#### Scenario: Protected staging fails before AWG

- **WHEN** candidate peer claims change and protected staging then refuses
- **THEN** old AWG configuration and forwarding policy agree after compensation

#### Scenario: Unrelated tagged operation

- **WHEN** only Xray is selected while desired AWG authority differs
- **THEN** the run reconciles the required consumer or refuses before unsafe policy publication

### Requirement: REQ-DR-AWG — Retain complete AWG authority through acceptance

AWG upgrades MUST retain prior executable bytes, shared units, configuration and
activation state until all owned instances accept the candidate. Rejected
activation MUST restore that complete authority before restarting prior instances.
Check mode MUST remain predictive and foreign recovery state MUST refuse.

#### Scenario: Candidate executable or unit fails

- **WHEN** the new executable or unit cannot start a previously active instance
- **THEN** compensation restores the old executable, unit and configuration and recovers prior activation

### Requirement: REQ-DR-CHILD — Reclaim owned command descendants

CI subprocess control MUST retain safe process-group authority through cleanup and
reclaim surviving descendants before teardown, including when the command leader
has exited. Output MUST stay in private diagnostics without credential exposure.

#### Scenario: Exited leader leaves a descendant

- **WHEN** the leader exits with failure or a descendant retains output pipes beyond the deadline
- **THEN** the command fails and no descendant continues work after cleanup returns

#### Scenario: Successful leader leaves descendants

- **WHEN** a successful command leader exits while descendants are still active
- **THEN** success is returned only after owned descendants are reclaimed

### Requirement: REQ-DR-ENV-ISOLATION — Refuse the reserved default alias

Environment entrypoints MUST refuse `default` before Terraform execution or
private-input access. `prod` MUST retain its legacy default workspace. Blue-green
MUST require distinct admitted state identities before green provisioning.

#### Scenario: Production alias collision

- **WHEN** blue-green selects prod and default as its two environment names
- **THEN** it refuses before provisioning, decryption or state changes

### Requirement: REQ-DR-UPCLOUD-OUTPUTS — Review the replacement server outputs

The controller MUST check the saved plan against an explicit list of reviewed
UpCloud output names at plan time and again before apply. The list MUST match
the provider root. It MUST include `service_ipv4` and `service_ipv4_addresses`
when the primary address carries client traffic. A computed address can be
unknown at plan time. The change summary MUST omit output values and no-op
entries. Output changes alone MUST still require the approved plan.

#### Scenario: Create or reconcile a replacement

- **WHEN** the root reports a computed service address and an empty service address list
- **THEN** creation can proceed to review, an unchanged plan reports no changes, and an output update remains visible for approval.
- Test: tests/unit/test_recovery_provider.py::test_recovery_outputs_match_the_reviewed_upcloud_root
- Test: tests/unit/test_recovery_provider.py::test_recovery_admits_primary_service_outputs_without_exposing_values
- Test: tests/unit/test_recovery_provider.py::test_output_only_reconciliation_still_requires_saved_plan_apply

#### Scenario: The plan exceeds the replacement scope

- **WHEN** a plan includes an unreviewed output, an unsupported output action or a floating IP resource
- **THEN** review refuses the plan even if the standard service outputs are present.
- Test: tests/unit/test_recovery_provider.py::test_service_outputs_do_not_authorize_other_changes
- Test: tests/unit/test_recovery_provider.py::test_runtime_rechecks_service_outputs_before_applying_saved_plan

### Requirement: REQ-DR-STATE-ATOMIC — Publish only complete state artifacts

Encrypted backup and state restoration MUST use private owned temporary files.
Failed encryption, decryption or state validation MUST preserve accepted outputs
and remove only the invocation's temporary data. Published backups MUST remain
distinct under concurrent or same-second calls and retain exact-environment selection.

#### Scenario: Interrupted encryption or invalid restoration

- **WHEN** encryption cannot finish or restoration receives truncated ciphertext
- **THEN** no incomplete final backup appears and the prior working state remains unchanged

### Requirement: REQ-DR-SHARE-READ — Limit published recipient read authority

Published share directories MUST permit traversal and listing only to their owner
and nginx group. Bundle files MUST permit reading only to that owner and group.
Convergence MUST repair old modes without changing recipient bytes.

#### Scenario: Existing publicly readable bundle

- **WHEN** an accepted share tree contains old world-readable files and directories
- **THEN** convergence retains its bytes, nginx can read it and an unrelated UID cannot list or read it

### Requirement: REQ-DR-HOPPING-ADMISSION — Refuse unsupported recipient hopping

RIPDPI and official sing-box export MUST retain the admitted Hysteria hopping range and interval. RIPDPI export MUST enforce the qualified client interval limits. Invalid recipient hopping MUST fail before publication. Other existing format and transport compatibility checks MUST remain effective. A failed replacement MUST preserve the prior recipient artifact; credentials MUST NOT appear in the failure result.

#### Scenario: RIPDPI recipient selects a hopping profile

- **WHEN** a selected Hysteria profile has a valid nonempty port range and format ripdpi
- **THEN** generation preserves identical port and interval semantics in standard fields and extras

#### Scenario: Replacement has an invalid interval

- **WHEN** a replacement hopping profile fails interval admission
- **THEN** generation emits no partial payload and leaves the prior published recipient artifact intact

#### Scenario: Hopping is disabled

- **WHEN** the selected profile has no hopping port range
- **THEN** the recipient keeps its fixed server port without hopping fields

### Requirement: REQ-DR-RESTORE-COMPLETE — Verify all selected restore inputs

The restore drill MUST validate every required artifact selected by the effective
backup profile, including subscription authority, auxiliary transports and topology
configuration. Missing or empty selected artifacts MUST preserve prior success
evidence and restored secret cleanup MUST precede successful publication.

#### Scenario: Snapshot contains baseline files only

- **WHEN** subscription-only, Naive or split-hop is selected but the snapshot lacks its required files
- **THEN** the drill fails, removes its owned restore tree and publishes no new success marker

### Requirement: REQ-DR-MIRROR-STOP — Retire disabled mirror execution

Changing mirror enabled from true to false MUST stop and disable its exact owned
execution units before other publication changes. It MUST preserve accepted payloads,
replay and revocation authority. Fresh disabled and repeated disabled convergence
MUST be safe and idempotent; check mode MUST not stop or delete runtime state.

#### Scenario: Enabled mirror becomes disabled

- **WHEN** the mirror toggle becomes false while subscription-host remains enabled
- **THEN** no future scheduled pull starts, including after restart, and retained delivery authority remains intact

### Requirement: REQ-DR-PROCEDURE — Include complete recovery prerequisites

Both recovery paths and the restore dry-run MUST include the current pinned SSH,
recovery foundation, management handoff and private deployment-input prerequisites
before deployment. Dependent Make phases MUST be separate ordered commands.

#### Scenario: Recovery on a fresh operator workstation

- **WHEN** the operator follows either documented recovery path
- **THEN** the procedure provides the complete prerequisite sequence and does not imply missing private inputs are generated automatically

### Requirement: REQ-DR-DHCPV6 — Preserve scoped address acquisition

The guest firewall MUST admit DHCPv6 UDP 547-to-546 replies and 546-to-547 requests
only on an admitted uplink with appropriate IPv6 scope. Exact configured IPv6
server addresses MAY support legacy unicast exchanges. Wrong interfaces, ports and
unapproved global sources MUST remain denied, including under strict egress.

#### Scenario: DHCPv6 bootstrap or rebind under strict policy

- **WHEN** an admitted uplink exchanges multicast discovery and a valid server reply
- **THEN** address acquisition succeeds while equivalent traffic on an unrelated interface or from an unapproved source is denied

### Requirement: REQ-DR-ONBOARDING-RECEIPT — Report the fixed promotion refusal in the receipt

In deploy mode, when recovery or cloud promotion finalization refuses with a category in the baseline controller's fixed reason set, the controller MUST publish that category as the failure receipt `reason`. It MUST publish `onboarding-refused` for any other onboarding failure.

#### Scenario: Known promotion refusal

- **WHEN** finalization refuses with `recovery-promotion-target-mismatch`
- **THEN** the baseline failure receipt reason is `recovery-promotion-target-mismatch`

#### Scenario: Unlisted promotion category

- **WHEN** finalization refuses with a category outside the fixed reason set
- **THEN** the baseline failure receipt reason is `onboarding-refused`

### Requirement: REQ-DR-ONBOARDING-PAYLOAD — Carry the emitter payload input category

The client emitter MUST report a failed input command (Terraform output or SOPS decrypt) or an exhausted payload deadline as `payload-input-unavailable` or `payload-deadline-exceeded`. The sentinel installer MUST map exactly those emitter lines to the same categories, and finalization MUST report them as `recovery-promotion-payload-input-unavailable` and `recovery-promotion-payload-deadline-exceeded`.

#### Scenario: Missing Terraform workspace data

- **WHEN** a deploy-mode cloud promotion runs in a checkout where `terraform-env.sh output` fails
- **THEN** the emitter prints only `client-payload: payload-input-unavailable`
- **AND** the baseline failure receipt reason is `recovery-promotion-payload-input-unavailable`

### Requirement: REQ-DR-ONBOARDING-PRIVATE — Keep unknown failure detail generic

Each layer MUST map an unknown failure to its existing generic category, and no receipt, error or stderr line MUST contain a path, address, alias, secret value or child output other than the fixed emitter refusal line.

#### Scenario: Private child stderr

- **WHEN** a child command fails with any other stderr, such as a message that names a path
- **THEN** the installer reports `command-failed` and finalization reports `recovery-promotion-finalization-refused`
- **AND** the child stderr text appears in no error or receipt

# ansible/deployment-readiness-runtime Specification

Covers: `ansible/roles/monitoring/templates/logrotate-xray.j2`, `ansible/roles/xray-runtime/*`, `scripts/transport_destination_policy.py`, `ansible/roles/watchdog/*`, `ansible/roles/hysteria/*`

## Purpose
Keep routine maintenance, host packages, forwarded device traffic, watchdog
recovery and runtime pins from causing outages or crossing the documented
security boundaries on every production deployment profile.

## Requirements

### Requirement: REQ-DRR-ROTATE — Rotate Xray logs without a restart

Xray log rotation MUST use `copytruncate` and MUST NOT run a rotation script. It MUST NOT call the generation controller or `systemctl restart xray.service` on any profile.

#### Scenario: A production profile omits the optional toggle

- **WHEN** the rotation policy renders for any `group_vars/vpn-*.yml` profile
- **THEN** it contains `copytruncate`
- **AND** it contains no `postrotate`, `prerotate`, `firstaction` or `lastaction` script

#### Scenario: No protected frontend is enabled

- **WHEN** the profile is subscription-only or disables every protected frontend
- **THEN** the policy is the same and still runs no restart

#### Scenario: A nonempty log rotates under a running Xray

- **WHEN** logrotate forces the rendered policy against a running Xray with a nonempty access log
- **THEN** the Xray main PID is unchanged, a rotated copy exists and authenticated client traffic still succeeds

### Requirement: REQ-DRR-RESOLVER — Keep the host resolver package set

The AmneziaWG role MUST NOT install `resolvconf`. Server interface
configurations MUST NOT set `DNS=`.

#### Scenario: AWG converges on a host with systemd-resolved

- **WHEN** the role installs its build and runtime packages
- **THEN** the package list does not contain `resolvconf`
- **AND** apt has no reason to remove `systemd-resolved` or `libnss-resolve`

### Requirement: REQ-DRR-AWGDEST — Refuse private AWG forwarding destinations

The firewall MUST drop forwarded packets that enter an AmneziaWG interface and
target an address in the canonical recipient deny policy, before the rule that
accepts new AWG flows to the uplink. The firewall list MUST equal the IPv4 and
IPv6 deny lists in `scripts/transport_destination_policy.py`.

#### Scenario: A device requests the metadata service

- **WHEN** an authenticated AWG device opens a flow to `169.254.169.254`
- **THEN** the forward chain drops it with a counter before the uplink accept

#### Scenario: The canonical policy changes

- **WHEN** a range is added to or removed from the canonical deny policy
- **THEN** a unit regression fails until the firewall list matches

#### Scenario: Ordinary recipient traffic

- **WHEN** a device opens a flow to a public destination
- **THEN** the existing uplink accept rule and conntrack replies still apply

### Requirement: REQ-DRR-WATCHDOG — Withhold restarts after failed validation

The watchdog MUST report a failed configuration validation as a red probe and
alert as before. It MUST NOT restart or recover a unit in a run where that
unit's configuration validation failed.

#### Scenario: nginx validation fails above the threshold

- **WHEN** `nginx -t` fails and the failure count reaches `fail_threshold`
- **THEN** the run records that the restart was withheld and does not call
  `systemctl restart nginx.service`
- **AND** the run stays red and alert rate limits still apply

#### Scenario: Xray validation fails above the threshold

- **WHEN** the Xray server validator fails and the threshold is reached
- **THEN** the run does not call the generation controller for `xray.service`

#### Scenario: A liveness failure with a valid configuration

- **WHEN** a unit is inactive or its listener is absent and validation passes
- **THEN** the existing bounded restart or guarded recovery still runs

### Requirement: REQ-DRR-HYSTERIA — Require a stable Hysteria pin

The Hysteria role MUST refuse a `hysteria.version` that does not match
`^v[0-9]+[.][0-9]+[.][0-9]+$` before it downloads or publishes a runtime.

#### Scenario: A pre-release pin

- **WHEN** `hysteria.version` is `v2.9.0-rc1` or empty
- **THEN** the pre-flight assertion fails before any acquisition task

### Requirement: REQ-DRR-XRAY-RUNTIME — Bounded Xray sniffing, sandbox and file limit

Every Xray inbound that enables sniffing MUST set `routeOnly` so the requested destination reaches egress unchanged. The Xray unit MUST set `ProtectProc=invisible`, `PrivateDevices`, `ProtectClock`, `ProtectKernelLogs`, `ProtectHostname` and `UMask=0077`, and its `LimitNOFILE` MUST be lower than the baseline `fs.file-max`.

#### Scenario: Sniffed name differs from the requested destination

- **WHEN** a client requests an address and the sniffed TLS name differs
- **THEN** routing rules can match the sniffed name and the outbound request keeps the requested address

#### Scenario: Unit file limit

- **WHEN** the unit and the baseline sysctl render
- **THEN** the unit `LimitNOFILE` is lower than `fs.file-max`

## MODIFIED Requirements

### Requirement: REQ-OPS-ROUTE-SCOPE — Only operator Tailnet transports are probed

A Tailnet transport is a management address inside `100.64.0.0/10` or `fd7a:115c:a1e0::/48`, IPv4-mapped forms included, or a host name that resolves to such an address. The controller MUST resolve a host-name transport before the warm-up probe and MUST refuse with `management-route-unmeasured` when the name cannot be resolved. The CI Tailnet handoff run, public addresses and host names that resolve only to public addresses MUST NOT get a warm-up or measurement probe.

#### Scenario: CI handoff and public transport are not probed

- **WHEN** the run is the CI Tailnet handoff run, or the transport is a public address or a host name that resolves only to public addresses
- **THEN** the controller sends no warm-up probe and no measurement probe

#### Scenario: Host name in the Tailnet is measured

- **WHEN** a deploy targets a host-name transport that resolves into `100.64.0.0/10`
- **THEN** the controller sends the warm-up probe and the ten measurement probes and applies the same thresholds as for a Tailnet address

#### Scenario: Unresolvable host name refuses

- **WHEN** a dry-run targets a host-name transport that does not resolve
- **THEN** the run stops with `management-route-unmeasured` before the readiness probe

# ansible/client-routing-lists Specification

Covers: `ansible/roles/nginx-xhttp/files/routing_lists_refresh.py`

## Purpose
The routing-list refresher publishes client routing data from a moving feed without letting that feed widen what leaves the tunnel.

## Requirements

### Requirement: REQ-ROUTING-LISTS-ADMISSION — Bounded direct rules

The refresher MUST refuse a candidate with a direct name or network that is wider than the policy limits, and MUST keep the served generation after any refusal. A rule that the operator writes for a local destination MUST be exempt from these limits. An entry from a feed tag MUST NOT get this exemption. Every direct rule MUST pass the canary checks.

#### Scenario: Operator profile with local rules

- **WHEN** the operator profile lists `domain:local`, `127.0.0.0/8` and `100.64.0.0/10` as direct rules
- **THEN** the refresher admits the candidate and publishes these rules.

Test: `tests/unit/test_routing_lists_refresh.py::test_literal_local_names_and_ranges_are_admitted`

#### Scenario: Feed with a wide local entry

- **WHEN** a feed tag on a direct rule contains the name `local` or the network `100.64.0.0/10`
- **THEN** the refresher refuses the candidate and the served generation does not change.

Test: `tests/unit/test_routing_lists_refresh.py::test_unsafe_candidate_keeps_the_previous_generation`

#### Scenario: Canary inside a local range

- **WHEN** an address in `must_not_direct_ips` is inside a local range that the operator lists as direct
- **THEN** the refresher refuses the candidate with `feed-direct-canary`.

Test: `tests/unit/test_routing_lists_refresh.py::test_local_and_public_literals_always_check_canaries`

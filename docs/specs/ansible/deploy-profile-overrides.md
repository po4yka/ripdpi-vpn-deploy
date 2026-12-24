# ansible/deploy-profile-overrides Specification

Covers: `scripts/check-deploy-profile.py`, `ansible/role-tiers.yml`, `ansible/group_vars/*.yml`, `ansible/playbooks/tasks/public-site-preflight.yml`, `ansible/playbooks/tasks/vpn-toggle-preflight.yml`, `scripts/opslib/vpn_profile.py`

## Purpose
Define where the transport toggles of a host come from, how deploy-time
variable overrides work outside version control, and
pin the decoy public-site identity as operator-supplied material that never
enters git.
## Requirements
### Requirement: REQ-SITE-OVERRIDE — Decoy origin is operator-supplied at deploy time

For `public_site_canonical_url`, committed group_vars profiles MUST carry only a neutral placeholder or the template that derives the origin from the encrypted `nginx_xhttp.server_name`. Only the profiles that `tests/unit/test_public_site_contract.py` lists MAY carry the template. For all other profiles, the real decoy origin MUST reach deploys exclusively through the validated `ANSIBLE_EXTRA_VARS_FILE` override.

#### Scenario: Committed profile is inspected

- **WHEN** any file under `ansible/group_vars/` declares
  `public_site_canonical_url`
- **THEN** its value is a neutral `vpn.example.com` placeholder origin or, in a
  listed profile, the exact derived-origin template, and no registered domain appears anywhere in committed
  profile defaults

#### Scenario: Production deploy supplies the decoy origin

- **WHEN** an operator runs a deploy with an `ANSIBLE_EXTRA_VARS_FILE`
  declaring `public_site_canonical_url`
- **THEN** the validator accepts a well-formed https origin and rejects every
  other shape (wrong scheme, host-only string, path-bearing URL, non-string)

#### Scenario: Override is forgotten

- **WHEN** a deploy on a cohort profile that enables `nginx-xhttp` or
  `hysteria` and carries the neutral placeholder runs without the override
- **THEN** convergence fails closed on the existing role asserts before any
  listener configuration changes

### Requirement: REQ-SITE-OVERRIDE-HISTORY — Rotation stays out of history

Rotating the decoy identity MUST be possible by editing only untracked,
operator-owned files and secrets, without touching committed files.

#### Scenario: Decoy domain rotation

- **WHEN** the operator registers a new decoy domain and updates the secrets
  `nginx_xhttp.server_name` plus their extra-vars override
- **THEN** no committed file under version control changes and no new
  association between this repository and the old or new domain is created

### Requirement: REQ-TOGGLE-EXPLICIT — One complete toggle map per host

Every `vpn` map MUST set every toggle in `toggle_role_map` of
`ansible/role-tiers.yml`, because Ansible replaces an earlier map with a later
one. No file under `ansible/` MUST give a toggle its own fallback. A missing
toggle MUST stop a run before any host change and MUST be named in the refusal.

#### Scenario: Committed map omits a toggle or a reader adds a fallback

- **WHEN** the deploy-profile guard runs on such a tree
- **THEN** it fails and names the file and the missing toggle or the line
- Test: tests/unit/test_deploy_profile_guard.py::test_vpn_map_that_omits_a_known_toggle_fails

#### Scenario: Private inventory omits a toggle

- **WHEN** a host variable or an override supplies an incomplete `vpn` map
- **THEN** the deployment controller refuses before it contacts a host, and
  every playbook that reads a toggle refuses in its first checks
- Test: tests/unit/test_vpn_toggle_preflight.py::test_real_ansible_refuses_an_incomplete_map_and_a_removed_cohort

### Requirement: REQ-PROFILE-RETIRED — A removed profile names its replacement

`retired_profiles` in `ansible/role-tiers.yml` MUST map each removed cohort name
to its replacement. Inventory rendering, the deployment controller and the
playbook preflight MUST refuse the removed name and print the replacement.

#### Scenario: Inventory still uses a removed cohort

- **WHEN** an inventory selects `fullstack`
- **THEN** the run refuses and says to use `device-full`
- Test: tests/unit/test_deploy_controller.py::test_removed_cohort_refuses_with_its_replacement_before_any_host_command

### Requirement: REQ-ROLE-REVIEW — Idle research roles have a decision date

`role_reviews` in `ansible/role-tiers.yml` MUST give `snell`,
`dns-morph-bridge` and `hysteria-realm` a `review_by` date, a `promote_if`
criterion and a `delete_if` criterion while they are research roles. The
deploy-profile guard MUST fail after `review_by`, and MUST refuse an entry that
is incomplete or names a role outside the research tier.

#### Scenario: Review date passes

- **WHEN** the guard runs on a UTC date after `review_by`
- **THEN** it fails, names the role and both criteria, and says to promote the
  role, delete it, or set a later date with evidence
- Test: tests/unit/test_deploy_profile_guard.py::test_overdue_role_review_says_what_to_do

#### Scenario: Role leaves the research tier

- **WHEN** a role with a review entry is promoted or deleted
- **THEN** the guard fails until the entry is removed
- Test: tests/unit/test_deploy_profile_guard.py::test_role_review_entry_must_match_a_research_role

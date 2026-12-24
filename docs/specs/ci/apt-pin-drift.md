# ci/apt-pin-drift Specification

Covers: `scripts/check-apt-pin-drift.py`, `.github/workflows/apt-pin-drift.yml`, `tests/unit/test_apt_pin_drift.py`

## Purpose
Keep exact apt version pins installable on nodes that run unattended upgrades. A node that took a newer security build cannot install an older pinned build without a downgrade, so a lagging pin fails the deployment.

## Requirements

### Requirement: REQ-APTPIN-DETECT — Fail when a pin lags the archive

The check MUST discover every exact `name=version` pin in the `ansible.builtin.apt` tasks of `ansible/roles/*/tasks/`, resolving role-default templates. For each pin it MUST compare the version with the newest version of that package in the update and security pockets of the pin's release (Ubuntu noble, Debian trixie, amd64 index) using dpkg version ordering. It MUST exit 1 and print the file, package, pinned version, release, newer pocket and newer version when the archive is newer. It MUST exit 0 when no pin lags and exit 2 when it cannot run.

#### Scenario: Pin older than a security build

- **WHEN** a noble role pins `certbot=2.9.0-1` and noble-security carries `2.9.0-1ubuntu0.1`
- **THEN** the check exits 1 and names `certbot`, `2.9.0-1`, `noble-security` and `2.9.0-1ubuntu0.1`

### Requirement: REQ-APTPIN-CLASSIFY — Every pin has a release or a third-party exemption

A role with a pin MUST be listed in `ROLE_RELEASE` or `THIRD_PARTY_ROLES`; a pin whose version comes from a map keyed by the distribution release needs no role entry, because the map key names the release. Any other pin in an unlisted role or an unresolvable template MUST stop the check with exit 2 instead of skipping the pin. Pins from third-party repositories MUST NOT be compared with distribution pockets.

#### Scenario: New role adds a pin

- **WHEN** a role absent from both tables adds an exact apt pin whose version does not come from a map keyed by the distribution release
- **THEN** the check exits 2 and names the role

### Requirement: REQ-APTPIN-SCHEDULE — Run on role changes and daily

`apt-pin-drift.yml` MUST run on pull requests that touch `ansible/roles/**`, the script or the workflow, on a daily schedule and on manual dispatch, with read-only permissions and pinned actions. Unit tests MUST use recorded archive excerpts and make no network calls.

#### Scenario: Archive publishes a security build

- **WHEN** the daily run finds a newer security build than a pin
- **THEN** the run fails and the pin is bumped together with the node upgrade

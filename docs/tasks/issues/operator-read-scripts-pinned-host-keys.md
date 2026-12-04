---
id: SEC-1796398642018725
title: Pin host keys in the operator node-read scripts
kind: bug
status: backlog
area: security
priority: medium
risk: standard
owner: unassigned
parent: null
blocked_by: []
spec_mode: required
openspec_change: sec-1796398642018725-operator-read-scripts-pinned-host-keys
created: 2026-12-04
updated: 2026-12-04
related_tasks: [SEC-1794287701595900]
---

## Goal

`scripts/probing-summary.sh`, `scripts/sub-reads.sh` and `scripts/field-analytics-block.sh` connect to an existing node with `StrictHostKeyChecking=accept-new` and the operator's ambient SSH configuration, then run `sudo` commands there (the probing aggregator, the subscription read log, a staging nftables table). A connection to a reprovisioned or newly addressed node therefore trusts any host key, so a path attacker can answer it and receive the operator's privileged session. `scripts/issue-bootstrap.sh` already connects to the same nodes with strict checking against the pinned `INSPECT_KNOWN_HOSTS` file. `SEC-1794287701595900` pins first contact during bootstrap and names only `scripts/bootstrap_readiness.py`; these three post-deploy read scripts are outside its scope. They connect only with strict checking against the pinned file and refuse a node without a pin.

## Acceptance criteria

1. The three scripts connect with `-F /dev/null`, `StrictHostKeyChecking=yes`, `UpdateHostKeys=no`, `GlobalKnownHostsFile=/dev/null` and `UserKnownHostsFile` set to the same pin source as `scripts/issue-bootstrap.sh` (`INSPECT_KNOWN_HOSTS`, default `~/.ssh/known_hosts`); `git grep accept-new -- scripts` finds only `scripts/bootstrap_readiness.py`, which `SEC-1794287701595900` owns.
2. A host-key mismatch or a missing pin makes each script exit non-zero with one categorical message that names the pin file and no address, and nothing is written to the local report path.
3. A regression test runs each script with a stub `ssh` in `tests/stubs/bin/` and the node address and admin user supplied without a provider call (an existing stub boundary such as the `tofu` stub there), asserts the strict options and the pin path in the recorded argv, and asserts the refusal when the stub exits 255; it fails on the current code.
4. `docs/how-to/field-analytics-acceptance.md` and any other page that describes these scripts name the pin input.

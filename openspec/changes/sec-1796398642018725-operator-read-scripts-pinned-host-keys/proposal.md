# Change: Pin host keys in the operator node-read scripts

Task ID: `SEC-1796398642018725`

## Why

`scripts/probing-summary.sh`, `scripts/sub-reads.sh` and `scripts/field-analytics-block.sh` reach an existing node with `StrictHostKeyChecking=accept-new` and the operator's ambient SSH configuration, then run privileged commands there. A connection to a reprovisioned or newly addressed node trusts any host key, so an active adversary on the operator path can answer it and receive a `sudo` session and the data it returns. The repository threat model assumes that adversary. `scripts/issue-bootstrap.sh` already reaches the same nodes with strict checking against the pinned `INSPECT_KNOWN_HOSTS` file. `SEC-1794287701595900` covers first contact during bootstrap only.

## What Changes

- The three scripts connect with strict host key checking against the pinned known_hosts file used by `scripts/issue-bootstrap.sh`, ignore the operator's SSH configuration and never learn a new key.
- A missing pin or a mismatch refuses with a categorical message before any report is written.

## Capabilities

### New Capabilities

- `security/operator-read-pinned-host-keys`: post-deploy operator read scripts connect only to a pinned host key.

### Modified Capabilities

- None.

## Impact

- Scripts: `scripts/probing-summary.sh`, `scripts/sub-reads.sh`, `scripts/field-analytics-block.sh`.
- Tests: a new stub `ssh` under `tests/stubs/bin/` and a test in `tests/unit/`.
- Docs: `docs/how-to/field-analytics-acceptance.md` and any page that describes the scripts.
- Operators: a node without a pin in the known_hosts file is refused until the pin is recorded.

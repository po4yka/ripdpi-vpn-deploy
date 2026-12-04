## Context

The three scripts resolve the node address and admin user from Terraform output, build `ssh_opts` with `StrictHostKeyChecking=accept-new`, and run `sudo` commands on the node. `scripts/issue-bootstrap.sh` uses `-F /dev/null`, `StrictHostKeyChecking=yes`, `UpdateHostKeys=no`, `GlobalKnownHostsFile=/dev/null` and `UserKnownHostsFile` from `INSPECT_KNOWN_HOSTS` (default `~/.ssh/known_hosts`), and maps exit 255 to a pinned-connection refusal.

## Goals / Non-Goals

- Goal: no post-deploy operator read script trusts an unpinned host key.
- Non-goal: first contact with a new node, which `SEC-1794287701595900` owns, and changing what the scripts read.

## Decisions

- Reuse the `issue-bootstrap.sh` option set and pin input. Rejected: a new pin variable, because operators already maintain `INSPECT_KNOWN_HOSTS` for the same nodes.
- `-F /dev/null` drops ambient configuration, so the scripts pass the Terraform SSH port and an optional explicit identity the same way `issue-bootstrap.sh` does.
- Map ssh exit 255 to one categorical refusal and remove the partially written local report.

## Contracts and ownership

- `scripts/probing-summary.sh`, `scripts/sub-reads.sh`, `scripts/field-analytics-block.sh`, the new stub and test, the field-analytics how-to. One writer.

## Risks / Trade-offs

- An operator who relied on `accept-new` for a recreated node is refused -> the message names the pin file; recording the pin is the existing bootstrap step.
- Dropping ambient configuration can drop a port or identity an operator set there -> the scripts take both from the same inputs as `issue-bootstrap.sh`.

## Migration Plan

Forward only. Rollback reverts the change.

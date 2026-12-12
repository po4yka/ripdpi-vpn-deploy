# Change: Unify reviewed fleet and device operations

Task ID: `OPS-1797062557215404`

## Why

A second check can reopen a completed issue and block revocation. The plan and
recipient files can also change between review and use.

## What Changes

- BREAKING: Require a reviewed plan identity and a separate runtime review.
- Bind device actions to the selected fleet, retain bounded operation data and
  publish complete recipient generations.
- Separate refresh, rotation and replacement. Select a fixed recovery snapshot.

## Capabilities

### New Capabilities

- `operations/reviewed-control-plane`: reviewed operation execution.

### Modified Capabilities

- None.

## Impact

The operator CLI, Make, deployment and device scripts, private storage and recovery
instructions change. The provider resources and transport protocols stay the same.

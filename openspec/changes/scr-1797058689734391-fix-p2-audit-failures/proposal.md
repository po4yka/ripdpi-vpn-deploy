# Change: Align transport policy and capacity

Task ID: `SCR-1797058689734391`

## Why

Inconsistent profile defaults, health evidence and address claims can produce unusable profiles or exclude a healthy node. Literal direct rules can bypass the routing policy. Completed operations and closed sessions consume capacity.

## What Changes

Apply the effective transport policy to clients and probes. Reserve addresses across the node. Validate the full direct set. Bound retained device history and release active UDP slots at close. Verify the existing REALITY cohort filter.

## Impact

This affects configuration generation, checks and service behavior. No change to a live fleet is part of this work.

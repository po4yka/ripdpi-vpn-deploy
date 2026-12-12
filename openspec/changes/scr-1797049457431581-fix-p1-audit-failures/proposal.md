# Change: Repair device delivery and operator checks

Task ID: `SCR-1797049457431581`

## Why

The audit found inconsistent access expiry, listener checks, endpoint decisions, telemetry and replica admission. A successful operator command can leave a device or node in the wrong state.

## What Changes

Bind recipient files to the current grant. Preserve individual expiries and keep recovery possible at capacity or after expiry. Check the actual socket families and redirected ports. Exercise XHTTP in smoke tests. Preserve observed endpoint failures, target identity and TCP metrics. Require source parity and a known backup destination.

## Impact

Device operations, subscription delivery, operator checks, monitoring and backup. No provider or production changes are part of this pull request.

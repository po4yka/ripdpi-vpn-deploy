---
id: SCR-1796397516049530
title: Stop reporting an unverifiable UDP probe in the node healthcheck
kind: bug
status: backlog
area: scripts
priority: low
risk: standard
owner: unassigned
parent: null
blocked_by: []
spec_mode: not-required
openspec_change: null
created: 2026-12-04
updated: 2026-12-04
spec_reason: regression-tested-single-module
related_tasks: []
---

## Goal

The UDP/443 block of `scripts/healthcheck.sh` runs `nc -u -w 1 -z` and greps for `succeeded`. UDP has no handshake, so the result says nothing about Hysteria reachability; on failure it prints "unverified" and never fails the healthcheck, and on "success" it prints `OK` for a probe that proved nothing. The healthcheck either checks Hysteria with a real handshake or stops reporting a UDP result and points to the authenticated liveness probe.

## Acceptance criteria

1. `scripts/healthcheck.sh` no longer prints `OK` from an `nc -u` probe.
2. Either a Hysteria2 handshake with the pinned client and a generated test profile fails the healthcheck on handshake failure, or the step is removed and the output names the authenticated protocol liveness probe as the Hysteria check.
3. A regression test runs the script with stub `nc`, `openssl` and `curl` binaries and shows that the UDP step neither reports `OK` from `nc` nor hides a handshake failure; it fails on the current code.
4. The doc that describes the healthcheck matches the new behaviour.

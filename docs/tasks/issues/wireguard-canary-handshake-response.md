---
id: MON-1796397838235578
title: Accept the WireGuard canary only on a valid handshake response
kind: bug
status: backlog
area: monitoring
priority: medium
risk: standard
owner: unassigned
parent: null
blocked_by: []
spec_mode: required
openspec_change: mon-1796397838235578-wireguard-canary-handshake-response
created: 2026-12-04
updated: 2026-12-04
related_tasks: [SCR-1796397953358001, TST-1796397673583954, SCR-1796397612313555]
---

## Goal

`run_wg` in `scripts/tspu-canary.sh` sends a type-1 header followed by zero bytes and reports `pass` on any UDP reply within 3 s. It never builds a valid initiation and never checks the reply, so a middlebox echo or an unrelated datagram counts as a pass, and a dropped initiation looks the same as a wrong endpoint. The probe sends a real WireGuard handshake initiation for a dedicated canary peer and passes only on a matching handshake response, as `docs/decisions/0025-operator-script-decisions.md` already requires ("a probe fails when its canary endpoint does not return the expected response shape").

## Acceptance criteria

1. With a configured canary peer (its own key pair and the endpoint's public key, read from a private file and never from the command line), the probe sends a valid handshake initiation and reports `pass` only for a 92-byte reply whose first four bytes are `02 00 00 00` and whose receiver index equals the initiation's sender index.
2. A reply of any other length, type or receiver index reports `fail` with a categorical reason; silence within the deadline reports `fail`.
3. Without a configured canary peer the probe reports `skip`, not `fail`.
4. The canary peer key is used by the canary only, never copied to a device, and no key value appears in output or state files.
5. Unit tests with a stub UDP responder cover the matching response, a wrong-shape reply, a wrong receiver index and silence; the wrong-shape test fails on the current code, which reports `pass` for any reply, and passes after the fix.
6. The ADR entry for the canary and the operator documentation describe the new canary peer input.

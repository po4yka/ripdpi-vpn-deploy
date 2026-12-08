---
id: ANS-1796396521355533
title: Build the operator-certificate listener list from role declarations
kind: bug
status: backlog
area: ansible
priority: medium
risk: standard
owner: unassigned
parent: null
blocked_by: []
spec_mode: required
openspec_change: ans-1796396521355533-tls-identity-declared-operator-listeners
created: 2026-12-04
updated: 2026-12-04
related_tasks: []
---

## Goal

The production two-identity guard in `ansible/playbooks/tasks/tls-identity-preflight.yml` counts every enabled listener that presents the operator certificate. Today `_tls_identity_operator_listeners` is a hard-coded pair (Hysteria on its UDP port and nginx-xhttp on its public TCP port), so another role that serves the operator certificate on the same address is not counted and the guard passes when it should refuse. Each role that serves the operator certificate declares its listener, and the guard builds its list from those declarations.

## Acceptance criteria

1. Every role that presents the operator certificate on a public listener declares that listener (protocol and port) in one documented place, and `tls-identity-preflight.yml` derives `_tls_identity_operator_listeners` from the declarations of the enabled roles instead of a literal list.
2. A production host with a borrowed REALITY target and any declared operator-certificate listener refuses unless `tls_identity_exception` holds a reason; the refusal message names each declared listener.
3. A regression test enumerates the roles that render the operator certificate path and fails when one of them has no listener declaration.
4. A test evaluates the preflight with a third declared listener enabled and shows that the guard refuses, which the hard-coded pair did not.
5. The existing Hysteria and nginx-xhttp cases keep their current verdicts, and a decision record under `docs/decisions/` describes the declaration contract.

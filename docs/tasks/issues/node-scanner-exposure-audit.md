---
id: SEC-1796189487243148
title: Audit node public exposure as an internet-wide scanner records it
kind: feature
status: backlog
area: security
priority: medium
risk: standard
owner: primary
parent: null
blocked_by: []
spec_mode: required
openspec_change: sec-1796189487243148-node-scanner-exposure-audit
created: 2026-12-02
updated: 2026-12-02
related_tasks: []
---

## Goal

An operator-run check shows, for each node address, what an internet-wide scanner records: open ports, TLS certificate names, HTTP and SSH banners, and open-proxy behaviour. It fails on the signals that public reports tie to address blocks, so the operator removes them before a scanner indexes the address.

## Acceptance criteria

- A Make target scans one exact node from the operator host and contacts no third-party lookup or scanning service.
- Every open TCP or UDP port that is not in the node's listener contract (`scripts/check-listener-contract.py`) fails the check.
- A TLS certificate whose names do not belong to the operator is reported per listener; a borrowed REALITY target is reported as a separate finding class, not a failure.
- An open HTTP or SOCKS proxy, a public SSH banner on a family node, and a default web server page fail the check.
- The report holds categories and counts, is written outside the repository with mode `0600`, and has no address in its file name.
- Unit tests drive the check against stub scan results for each finding class.

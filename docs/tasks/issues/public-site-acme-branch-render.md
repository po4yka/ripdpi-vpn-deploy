---
id: TST-1796397629161783
title: Render the managed-TLS site branch instead of splicing nginx output
kind: chore
status: backlog
area: testing
priority: low
risk: standard
owner: unassigned
parent: null
blocked_by: []
spec_mode: not-required
openspec_change: null
created: 2026-12-04
updated: 2026-12-04
spec_reason: test-only
related_tasks: []
---

## Goal

For managed TLS, `_port_80_servers(..., acme=True)` in `tests/unit/test_public_site_contract.py` cannot render the site template's alias branch, so it splits the rendered nginx config on `server {`, drops the primary server by string matching and appends `public-acme.conf.j2`. The string surgery can drop or keep the wrong block and does not test what the real templates render together. The test renders the managed-TLS branch directly.

## Acceptance criteria

1. The renderer used by the test (`scripts/render-snapshots.py` through the test's `renderer`) receives the inputs the alias branch reads (the ACME domains and related variables), so the site template renders its managed-TLS branch itself.
2. The test asserts on the rendered combination of the site template and `public-acme.conf.j2` with no `split("\nserver {")` filtering of the primary block before rendering.
3. The managed-TLS TCP/80 assertions keep their current expected server names and fail if the site template renders the primary TCP/80 server in the managed-TLS branch.

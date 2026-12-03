---
id: SCT-1796295524389433
title: Move SOPS and age recipients to hybrid ML-KEM-768 with X25519
kind: feature
status: backlog
area: secrets
priority: high
risk: high
owner: unassigned
parent: null
blocked_by: []
spec_mode: required
openspec_change: sct-1796295524389433-pq-sops-age-hybrid-recipients
created: 2026-12-03
updated: 2026-12-03
related_tasks: [SEC-1796287450681858]
---

## Goal

Every SOPS document and age file of the operator kit, the ops repository and CI is encrypted to one hybrid ML-KEM-768 with X25519 recipient, with a new data key. This is the first gap in the ranking of `docs/research/pq-key-agreement-inventory-2026-12.md`: the longest-lived ciphertext, and it protects every other secret.

## Acceptance criteria

- Gitleaks, the user-data policy, the operator kit scanner and `vpnd doctor` detect an `AGE-SECRET-KEY-PQ-1` key, before any hybrid key exists outside tests.
- The eight recipient validators accept a well-formed `age1pq1` recipient and refuse a malformed one.
- A check refuses a SOPS rule or document that mixes hybrid and classical age recipients.
- A kit audit, without decryption, reports zero X25519 recipients and zero X25519 stanzas, and every SOPS document has a new data key.
- The CI identity is hybrid, and a credentialed dry run passes with it.
- The secrets held in classical copies made before the move are rotated.

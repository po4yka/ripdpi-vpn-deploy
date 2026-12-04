---
id: SCR-1796397563019963
title: Name the netlink message constants in the bootstrap table parser
kind: chore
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
spec_reason: mechanical-refactor
related_tasks: []
---

## Goal

The netfilter table dump parser in `scripts/tailnet_bootstrap_probe.py` compares message kinds against bare numbers: `3` for `NLMSG_DONE` and `10 << 8` for an `NFT_MSG_NEWTABLE` reply in the nftables subsystem. The dump request in the same function is built from bare numbers too: socket protocol `12`, message type `(10 << 8) | 1` and flags `0x301`. Only inline comments explained the reply kinds, and those comments are gone, so the protocol meaning is invisible and easy to break. The request and the parser use named module constants.

## Acceptance criteria

1. Module constants `NLMSG_DONE = 3`, `NFNL_SUBSYS_NFTABLES = 10`, `NFT_MSG_NEWTABLE = 0`, `NFT_MSG_GETTABLE = 1`, `NETLINK_NETFILTER = 12` (the socket protocol) and the request flags (`NLM_F_REQUEST | NLM_F_DUMP`, today `0x301`) exist; the parser compares against `NLMSG_DONE` and `(NFNL_SUBSYS_NFTABLES << 8) | NFT_MSG_NEWTABLE`, and the dump request in the same function builds its type and flags from the named constants.
2. No bare `3`, `10 << 8`, `(10 << 8) | 1`, `0x301` or socket protocol `12` remains in the function.
3. `test_empty_netfilter_dump_requires_complete_kernel_reply` in `tests/unit/test_bootstrap_tailnet.py`, which drives `nftables_empty()` with done, table and malformed replies, passes unchanged; no new test is needed for a rename that it covers.

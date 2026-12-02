# OPS-1796187101182362: Promote split-hop from pilot to the production family path

## Objective

A production family cohort can run as a split-hop pair: Node A only accepts client flows and Node B is the only address that recipient sites see. Decision 0003 moves from pilot to an accepted production option, with recorded evidence.

## Ownership

Production profile files in `ansible/group_vars/`, the `site.yml` pair refusal and its unit test, decisions 0002, 0003 and 0007, `docs/how-to/split-hop-pilot.md`, `docs/how-to/deploy.md`, `docs/how-to/multi-cohort.md`. One writer, after the blocking tasks land.

## Execution

- [ ] OPS-1796188024565237 Run the promotion gate on one staging pair: collect the blocking tasks' staging evidence and a 72-hour soak record or waiver #feature !high @item:OPS-1796187101182362
- [ ] OPS-1796188140340874 Add production pair toggles and the site.yml refusal of a family-egress Node A without its Node B, with tests #feature !high @item:OPS-1796187101182362
- [ ] OPS-1796188232284582 Update decisions 0002, 0003 and 0007, the pilot guide, the deploy runbook and multi-cohort placement #feature !high @item:OPS-1796187101182362

## Verification

Planning: `./taskctl validate`, strict OpenSpec validation and `make docs-check`. Implementation: the unit test of the pair refusal, `make docs-check`, then `make check`. Staging: the blocking tasks' evidence and the soak record on one pair, with an authenticated client.

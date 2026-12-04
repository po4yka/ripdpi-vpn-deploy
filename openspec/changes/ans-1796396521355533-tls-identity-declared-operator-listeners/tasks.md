# ANS-1796396521355533: Build the operator-certificate listener list from role declarations

## Objective

The production two-identity guard counts every enabled listener that presents the operator certificate, from per-role declarations instead of a hard-coded pair.

## Ownership

`ansible/playbooks/tasks/tls-identity-preflight.yml`, the defaults of the roles that serve the operator certificate, `ansible/CLAUDE.md`, the preflight tests in `tests/unit/`. One writer.

## Verification

Planning: `./taskctl validate` and strict OpenSpec validation. Implementation: the preflight unit tests, `make validate`, then `make check` once before handoff (the change spans roles and a shared playbook task).

## Execution

- [ ] ANS-1796397403712595 Declare operator-certificate listeners in the serving roles and derive the preflight list from them, with a third-listener refusal test #bug @item:ANS-1796396521355533
- [ ] ANS-1796397416378899 Add a coverage test that fails for a role serving the operator certificate without a declaration, and document the contract in ansible/CLAUDE.md #bug @item:ANS-1796396521355533

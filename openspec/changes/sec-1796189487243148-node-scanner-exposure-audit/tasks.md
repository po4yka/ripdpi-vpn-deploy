# SEC-1796189487243148: Audit node public exposure as an internet-wide scanner records it

## Objective

An operator-run check shows, for each node address, what an internet-wide scanner records, and fails on the signals that public reports tie to address blocks.

## Ownership

A new check script under `scripts/`, its Make target and unit tests, `docs/how-to/deploy.md` acceptance section and the security reference. One writer.

## Execution

- [ ] SEC-1796189569555957 Add the outside-in scan of one node with listener contract comparison and finding classes, with unit tests on stub scan results #feature @item:SEC-1796189487243148
- [ ] SEC-1796189608588282 Add the Make target, the private report and the reference and deploy acceptance docs #feature @item:SEC-1796189487243148
- [ ] SEC-1796189648138063 Run the check on one staging node and record the finding classes #feature @item:SEC-1796189487243148

## Verification

Planning: `./taskctl validate`, strict OpenSpec validation and `make docs-check`. Implementation: the check's unit tests, `make python-lint`, `make docs-check`, then `make check`. Staging: one operator-authorized run on a staging node.

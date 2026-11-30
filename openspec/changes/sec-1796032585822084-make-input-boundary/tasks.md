# SEC-1796032585822084: Declare Makefile caller-input rules once per goal group

## Objective

Every Makefile goal that accepts caller data gets one declaration, and one
shared implementation applies the input boundary from it (Design A in
design.md). No step starts before the owner answers Q1-Q6 in design.md and the
sibling change that edits the `Makefile` has merged. If the owner chooses
Design B, or moves the export fix to a separate bug (Q5), update this file
first.

## Ownership

- `Makefile`: one writer at a time; every step below edits it, so the steps run
  in order on one branch, one commit per step (one commit per goal group in
  steps 4 and 6).
- `tests/unit/test_make_input_boundary.py` (new): drift test and macro tests.
- Existing Make boundary tests under `tests/unit/`: unchanged for valid
  invocations; new refusal cases are added in the step that migrates the group.
- `scripts/CLAUDE.md`, `scripts/DESIGN-NOTES.md`: step 7 only.

## Execution

- [ ] SEC-1796033889648385 Add the Makefile goal-group drift test with the reviewed current inventory #chore @item:SEC-1796032585822084
- [ ] SEC-1796034256423062 Close the export leak in emit-incy, emit-incy-config, emit-qr and the observability operator goals #chore @item:SEC-1796032585822084
- [ ] SEC-1796034664983261 Add the input declaration and the shared macro and migrate the recovery goal #chore @item:SEC-1796032585822084
- [ ] SEC-1796034988181477 Migrate the other early-chain goal groups to the declaration #chore @item:SEC-1796032585822084
- [ ] SEC-1796035118568952 Replace the hand-written credential origin lists with one shared list #chore @item:SEC-1796032585822084
- [ ] SEC-1796035371420606 Migrate the goal groups after the fleet include to the declaration #chore @item:SEC-1796032585822084
- [ ] SEC-1796035711656569 Reduce the drift fixture to the declaration and update the notes #chore @item:SEC-1796032585822084

Step details:

1. Turn the design.md Appendix B script into
   `tests/unit/test_make_input_boundary.py`. Store today's inventory as a
   reviewed fixture; the test fails when a block appears, disappears or
   changes, and names it.
2. In `emit-incy`, `emit-incy-config`, `emit-qr` and the observability operator
   block, unexport the copied originals plus `MAKEFLAGS MFLAGS` and clear
   `MAKEOVERRIDES`. Add `$(shell touch MARKER)` regression cases with recording
   stubs; each case fails on `e9e905c5`.
3. Add `_CALLER_INPUTS.<group>`, `_CALLER_CREDENTIALS`, `_CALLER_CONTROL` and the
   `caller_input_boundary` macro at the top of the `Makefile`. Migrate
   `recovery` (lines 95-112 at `e9e905c5`). `tests/unit/test_recovery_make.py`
   passes unchanged; add an undeclared-variable refusal case and a control
   variable environment case. Test the macro with hostile values.
4. Migrate the other early-chain groups (check-prereqs, operator automation,
   operator maintenance, repository policy, device-lifecycle,
   device-migration, probe-payload-throttle, setup-yubikey, emit-xray,
   issue-hysteria-ech, awg, prepare-disposable-promotion-intent), one commit
   each, with each group's existing test unchanged.
5. Replace the lists in blocks 402-427, 658-700, 725-764 and the single-name
   checks in 446-477, 482-516, 554-588, 768-776 with `_CALLER_CREDENTIALS`
   (Q3). Add command-line and ambient credential cases per credentialed goal.
6. Migrate the blocks after `-include .fleet.mk` with the default-or-literal
   entry point, one goal family per commit, merging the split blocks of each
   goal (staging cleanup, disposable liveness, deploy family, blue-green).
7. Reduce the drift fixture to the declaration table, update `scripts/CLAUDE.md`
   and `scripts/DESIGN-NOTES.md`, and run `make docs-check`.

## Verification

- Local, per step: `mise exec -- python3 -m pytest tests/unit/test_make_input_boundary.py`
  and the existing test file of each migrated group; one run on the operator
  machine's GNU Make 3.81 per step.
- Before handoff of the last step: `make check` (the change touches a shared
  security boundary).
- Remote CI: the unit-test lane on the pull request and on `main` at the exact
  merge SHA.
- Artifact: `make docs-check` shows no unplanned change in
  `docs/reference/make-targets.md`.
- Dry-run, staging, live and client: not applicable (verification.md).

## Context

`tests/unit/test_docs_index.py` checks file names, headings, table cells and diagram labels of the docs tree for forbidden labels. Carrier forms are matched case-insensitively; place, regulator and apparatus words are matched in exact case. The canary is installed as a daily cron entry that calls its Make target.

## Goals / Non-Goals

- Goal: no repository-owned identifier carries a forbidden label, and the check no longer needs a case exception.
- Non-goal: renaming the upstream third-party package or editing archived documents.

## Decisions

- Name the canary after what it measures (day-over-day DPI rule drift) and the wrapper after what it produces (a reachability verdict baseline). The exact names are chosen in implementation and must pass the tightened check.
- `scripts/install-operator-crons.sh` already rewrites its managed block; the new block calls the new target, so reinstalling removes the old line. No compatibility alias target is kept, because an alias would keep the forbidden name.
- References to the upstream package pin and its CLI stay; the docs check does not scan `requirements.in` or shell invocations.
- `LABEL_WORDS` moves the place, regulator and apparatus words into the case-insensitive group.

## Contracts and ownership

- `Makefile`, the two tools and their data file, `scripts/install-operator-crons.sh`, `scripts/transport-reachability-matrix.sh`, the baseline workflow, docs and ADR references, `tests/unit/test_docs_index.py`, the canary test file. One writer.

## Risks / Trade-offs

- An operator box with the old cron line runs a missing target until the crons are reinstalled -> the how-to names the reinstall step, and the old target is removed in the same change so the failure is visible in cron mail.
- Workflow artifact history keeps the old artifact name -> only new runs use the new name.

## Migration Plan

Reinstall operator crons after the change lands. Rollback reverts the change and reinstalls crons.

# Change: Rename identifiers that carry forbidden labels and tighten the label check

Task ID: `SCR-1796397953358001`

## Why

The repository rules forbid geographic, regulator and apparatus labels in file names, variable names, doc table cells and comments; cohorts and tools are named by technical signature. Two operator tools still carry such labels in their script, Make target, cron, workflow and test names. The docs label check matches those words only in their exact case so that the lower-case identifiers pass, which also lets new lower-case labels into headings and table cells.

## What Changes

- Rename the rule-drift canary (script, Make target, cron entry, test file) and the block-checker wrapper (script, URL set, workflow, artifact and state directory) to technical-signature names.
- Keep the upstream third-party package name and CLI where the pin and the invocation need them.
- Make the installed cron line migrate to the new Make target.
- Make `LABEL_WORDS` case-insensitive for place, regulator and apparatus words.

## Capabilities

### New Capabilities

- `operations/technical-signature-names`: operator tools carry no forbidden labels and the docs check matches them in any case.

### Modified Capabilities

- None.

## Impact

- Make: one target renamed (operator-visible).
- Scripts: the two tools, `scripts/install-operator-crons.sh`, `scripts/transport-reachability-matrix.sh`.
- CI: the baseline workflow file name and artifact name.
- Docs and tests: how-to pages, ADRs that cite the paths, `tests/unit/test_docs_index.py`, the canary test file.
- Order: the canary and block-checker tasks filed with this one edit the same files; whichever lands later rebases.

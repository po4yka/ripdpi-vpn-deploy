# SCR-1796397953358001: Rename identifiers that carry forbidden labels and tighten the label check

## Objective

The rule-drift canary and the block-checker wrapper carry technical-signature names, and the docs label check matches forbidden words in any case.

## Ownership

`Makefile`, the canary and block-checker scripts and URL set under `scripts/`, `scripts/install-operator-crons.sh`, `scripts/transport-reachability-matrix.sh`, the baseline workflow under `.github/workflows/`, current docs and ADR references, `tests/unit/test_docs_index.py`, the canary test file. One writer.

## Verification

Planning: `./taskctl validate` and strict OpenSpec validation. Implementation: `make docs-reference`, `make docs-check`, `python3 -m pytest tests/unit/test_docs_index.py` and the canary tests, `make shellcheck`, then `make check` once (the change touches CI and shared scripts).

## Execution

- [ ] SCR-1796398004745635 Rename the canary and block-checker identifiers, migrate the cron entry, and update docs and ADR references #chore !low @item:SCR-1796397953358001
- [ ] SCR-1796398019001350 Make LABEL_WORDS case-insensitive for place, regulator and apparatus words with a lower-case regression case #chore !low @item:SCR-1796397953358001

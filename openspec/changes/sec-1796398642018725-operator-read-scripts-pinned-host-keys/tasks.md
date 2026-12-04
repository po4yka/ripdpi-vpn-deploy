# SEC-1796398642018725: Pin host keys in the operator node-read scripts

## Objective

The post-deploy operator read scripts connect only to a node whose host key is pinned, and refuse otherwise.

## Ownership

`scripts/probing-summary.sh`, `scripts/sub-reads.sh`, `scripts/field-analytics-block.sh`, a stub `ssh` under `tests/stubs/bin/`, a new test in `tests/unit/`, `docs/how-to/field-analytics-acceptance.md`. One writer.

## Execution

- [ ] SEC-1796398710672385 Connect the three operator read scripts with strict checking against the pinned known_hosts file, refuse a missing or mismatched pin, and add the stub-ssh regression test and how-to update #bug @item:SEC-1796398642018725

## Verification

Planning: `./taskctl validate` and strict OpenSpec validation. Implementation: the new stub-ssh test, `python3 -m pytest tests/unit/test_field_analytics_acceptance.py tests/unit/test_probing_summary_remote.py`, `make shellcheck`, `make docs-check`.

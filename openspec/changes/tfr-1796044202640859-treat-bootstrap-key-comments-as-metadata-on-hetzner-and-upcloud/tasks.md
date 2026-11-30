# TFR-1796044202640859: Treat bootstrap key comments as metadata on Hetzner and UpCloud

## Objective

An edit of only the comment or trailing whitespace of the first administrative SSH key plans no change on existing Hetzner and UpCloud nodes, and a different administrator name or key algorithm or body still refuses the plan.

## Ownership

`terraform/providers/hetzner/{main.tf,variables.tf,tests/lifecycle.tftest.hcl}`, `terraform/providers/upcloud/{main.tf,variables.tf,tests/lifecycle.tftest.hcl}`, `tests/unit/test_provider_bootstrap_lifecycle.py`, `terraform/CLAUDE.md`, `terraform/providers/hetzner/CLAUDE.md`, `terraform/providers/upcloud/CLAUDE.md`.

## Execution

- [x] TFR-1796045813871598 Keep the registered Hetzner key text and refuse a different key body at a postcondition #bug @item:TFR-1796044202640859
- [x] TFR-1796047115809839 Keep the stored UpCloud login block and refuse a different user or key body at a postcondition #bug @item:TFR-1796044202640859
- [x] TFR-1796047600403944 Prove no-op comment edits and refused identity edits in mock and native lifecycle tests #bug @item:TFR-1796044202640859

## Verification

Local: `tofu test` in both roots, `python3 -m pytest -q tests/unit/test_provider_bootstrap_lifecycle.py -m native_runtime --fail-on-skip`, `make tf-test`, `make tf-policy-verify`, `tofu fmt -check` and `tofu validate` per root, `make task-check`. Remote CI: PR checks. Dry-run, staging, live, client and artifact: not applicable; no live action, and the next ordinary reviewed plan of each environment shows the no-op.

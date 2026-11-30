---
task_id: SEC-1796032585822084
change: sec-1796032585822084-make-input-boundary
commit_sha: null
local: required
local_evidence: null
remote_ci: required
remote_ci_evidence: null
dry_run: not_applicable
dry_run_evidence: "The change alters only how the Makefile hands caller values to operator programs; target argv and environment for valid inputs stay identical, which the unit tests with recording stubs prove. No deploy controller or rendered deployment input changes."
staging: not_applicable
staging_evidence: "No provider, host or staging resource behaviour changes."
live: not_applicable
live_evidence: "No deployed node or service changes."
client: not_applicable
client_evidence: "No client, bundle or transport contract changes."
artifact: required
artifact_evidence: null
---

# Verification

Planning only. The owner's decisions are recorded in design.md. No execution
step has started; every row below is pending until the mapped step runs.

## Requirement evidence

| Requirement | Execution step | Evidence | Result |
|---|---|---|---|
| REQ-MAKE-INPUT-DECLARED | SEC-1796034664983261 | `tests/unit/test_make_input_boundary.py` refusal cases for undeclared variables and a second goal; `tests/unit/test_recovery_make.py` | pending |
| REQ-MAKE-INPUT-LITERAL | SEC-1796034256423062 | Marker regression tests for `emit-incy`, `emit-incy-config`, `emit-qr` and an observability operator goal | pending |
| REQ-MAKE-INPUT-CHARSET | SEC-1796034664983261 | Quote, `$` and backtick refusal cases for the migrated `recovery` goal in `tests/unit/test_make_input_boundary.py` | pending |
| REQ-MAKE-INPUT-MAKE-VERSION | SEC-1796034664983261 | `mise.toml` pin; version guard refusal case in `tests/unit/test_make_input_boundary.py` | pending |
| REQ-MAKE-INPUT-CREDENTIALS | SEC-1796035118568952 | Command-line and ambient credential cases for every credentialed goal in `tests/unit/test_make_input_boundary.py` | pending |
| REQ-MAKE-INPUT-CONTROL | SEC-1796034664983261 | Recording stub environment check for a migrated goal | pending |
| REQ-MAKE-INPUT-DRIFT | SEC-1796033889648385 | `tests/unit/test_make_input_boundary.py` fails on an added hand-written block | pending |
| REQ-MAKE-INPUT-SURFACE | SEC-1796035711656569 | Existing `tests/unit/*_make.py` and boundary tests unchanged; `make docs-check` | pending |
| REQ-MAKE-INPUT-STEPWISE | SEC-1796034988181477 | One commit per migrated group; the existing test of each group passes in that commit | pending |

# Change: Package operator script libraries and share safe file and HTTP primitives

Task ID: `SCR-1796032247444463`

## Why

`scripts/` is one flat directory: 224 Python files and 70 shell files
(81 961 lines) at commit `e9e905c5`. Entry points and libraries are mixed.
136 Python files have hyphens in their names, so another module cannot import
them by name. Three names exist in both spellings (`operator-kit.py` and
`operator_kit.py`, `device-lifecycle.py` and `device_lifecycle.py`,
`device-migration.py` and `device_migration.py`); two of the pairs are a
deliberate wrapper and library convention. There is no package marker
and no packaging.

Code that is shared is copied instead of imported:

- 43 functions write a file atomically or privately (26 in 21 operator files,
  17 in 14 node files). They use 15 different combinations of file fsync,
  directory fsync, rename, explicit mode, `O_NOFOLLOW` and exclusive temporary
  name in operator files and 7 in node files. 19 fsync the file but not the
  directory after a rename.
- 37 JSON duplicate-key guards have 33 different source texts.
- 14 no-redirect HTTP handlers have 10 different source texts.
- 208 test files load production code with `importlib.util.spec_from_file_location`
  and each defines its own loader; 39 operator scripts, 11 role files and one
  `vpnd` module load code by path or change `sys.path`.

No copy has a known defect today. The cost is that a correction to one copy
does not reach the others, and a reviewer cannot tell a deliberate difference
from an accident. `design.md` gives the measurement scripts and the verdict for
each difference; `inventory.md` classifies every file in `scripts/`.

This change is a plan. It moves, renames and edits no script, role file or
test. The owner delegated the open questions; `design.md` records the
decisions. Other open changes edit files under `scripts/` now, so each step
waits for the changes that share its files.

## What Changes

- Add one Python package directory, `scripts/opslib/`, for the shared
  primitives and new operator library code.
  Every entry-point path stays the same: no Makefile recipe, workflow, cron
  line, document, skill, role or `vpnd` call changes its path.
- Add one shared safe-I/O module in that package: a private atomic write with
  the durable behaviour as the fixed floor and the deliberate differences as
  parameters, a JSON duplicate-key refusal, and the no-redirect opener that
  `authenticated_http.py` already provides.
- Move the copies in operator scripts to the shared module, one small group per
  step, each with its own test.
- Add one shared test helper that loads a hyphenated entry point by path, and
  move three tests to it; other tests move when they change for another
  reason.
- The 47 existing pure libraries stay where they are.
- Node-deployed role files keep their own helpers in this change.

No step is BREAKING for an operator: entry-point paths, Make targets, command
options, output and exit codes stay the same.

## Capabilities

### New Capabilities

- `operations/operator-script-layout`: the stable entry-point paths, the
  operator library package, the shared safe-I/O primitives and the shared test
  loader.

### Modified Capabilities

- None.

## Impact

- Scripts: new package directory and module under `scripts/`; later steps edit
  the operator scripts that hold a copy of a helper.
- Tests: new `tests/script_loader.py` helper and `tests/unit/test_safe_io.py`;
  later steps edit the tests of each migrated script.
- CI selection: `scripts/select-ci-checks.py` already follows file names and
  import names, and maps `__init__.py` to its package name, so a package
  module is selected through its importers without a selector change. A
  selector test case for a package path can follow once the open change to
  that file merges.
- Hooks: one `files:` pattern in `.pre-commit-config.yaml` names
  `scripts/template_render.py`; it changes only if that library moves.
- Ansible: no change in this plan. The 27 `scripts/` files that Ansible copies
  to a node stay where they are and do not import the package.
- `vpnd`: no change. `vpnd/src/vpnd/protected_file.py` stays in the `vpnd`
  package, which is built and installed apart from `scripts/`.
- Terraform, cloud-init, secrets schema, client contracts: no change.

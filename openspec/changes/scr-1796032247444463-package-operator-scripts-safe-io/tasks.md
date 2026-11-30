# SCR-1796032247444463: Package operator scripts and share safe file and HTTP primitives

## Objective

Operator libraries in `scripts/` are imported by name from one package, and operator code has one shared implementation of private atomic writes, JSON duplicate-key refusal and redirect refusal. No entry-point path changes, and no node-copied file imports the package. No step starts before the owner answers the questions in `design.md`.

## Ownership

Each step owns only the files that `design.md` (Migration Plan) names for it: the new `scripts/opslib/` package, `tests/script_loader.py`, `tests/unit/test_safe_io.py`, the operator scripts that hold the copy being moved, their tests, one `scripts/DESIGN-NOTES.md` section and one `scripts/CLAUDE.md` row. One writer per step; a step that touches a `scripts/` file starts only after every open change that edits the same file has merged. Role files, node-copied scripts, `scripts/select-ci-checks.py`, `Makefile`, workflows and `.pre-commit-config.yaml` are out of scope.

## Execution

- [ ] SCR-1796034447782518 Add scripts/opslib with safe_io write, create and strict JSON primitives and tests/unit/test_safe_io.py #chore @item:SCR-1796032247444463
- [ ] SCR-1796034908729619 Add tests/script_loader.py and move three hyphenated-script tests to it #chore @item:SCR-1796032247444463
- [ ] SCR-1796035056688569 Move the four liveness monitor atomic_json writers to opslib.safe_io #chore @item:SCR-1796032247444463
- [ ] SCR-1796035219749012 Move ops_deploy_inputs, porkbun-import-blocks, backup-configure, observability-contract and observability-staging-acceptance writers to opslib.safe_io #chore @item:SCR-1796032247444463
- [ ] SCR-1796035525942440 Move real-vps-awg-nat and real-vps-awg-nat-rotation writers to opslib.safe_io #chore @item:SCR-1796032247444463
- [ ] SCR-1796036106700332 Move staging cleanup guard, staging_lifecycle, prepare-observability-staging and retire-unbound-staging-client write primitives to opslib.safe_io #chore @item:SCR-1796032247444463
- [ ] SCR-1796037645580328 Move operator JSON duplicate-key guards to opslib.safe_io in batches of at most six files #chore @item:SCR-1796032247444463
- [ ] SCR-1796039607224063 Move authenticated_http.py into opslib with an error parameter and move the other operator redirect handlers to it #chore @item:SCR-1796032247444463
- [ ] SCR-1796041263888679 After owner approval move pure operator libraries into opslib one subsystem per step #chore @item:SCR-1796032247444463
- [ ] SCR-1796042441485757 After owner approval move test loaders to tests/script_loader.py in batches of at most 20 files #chore @item:SCR-1796032247444463

## Verification

- Each step: the step's own test files (named in `design.md`), `python3 -m pytest tests/unit/test_agent_instructions.py` when a note changes, and the tests of every migrated script.
- Before each pull request: `make check` (the steps change shared scripts).
- Tasking: `./taskctl validate`, `./taskctl openspec cli validate scr-1796032247444463-package-operator-scripts-safe-io --strict`, `make task-check`.
- CI: the checks that `scripts/select-ci-checks.py` selects for the changed paths.
- Dry-run, staging, live, client and artifact: not applicable; no step changes a host, a role or a node-copied file.

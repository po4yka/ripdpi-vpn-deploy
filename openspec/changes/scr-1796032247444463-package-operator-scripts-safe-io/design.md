## Context

Motivation is in `proposal.md`. All numbers below come from the scripts in
[Appendix: measurement scripts](#appendix-measurement-scripts), run from the
repository root at commit `e9e905c5`. They replace the audit numbers from
commit `ee6bf5fe` where the two differ. `inventory.md` holds the per-file
classification (M6 with the M7 marks).

Inputs that this design keeps, because a folder note records them as decisions:

- Scripts are shell or Python with the standard library and the pinned
  `PyYAML`, `Jinja2` and `certifi`; there is no build step, and a fresh
  checkout must run them (`scripts/CLAUDE.md`).
- The Makefile is the canonical operator surface. Make recipes, cron lines,
  workflows and documents call scripts by path (`AGENTS.md`).
- `destroy.sh` maps each provider to a separate exact-resource guard; never
  merge their state schemas or credential paths
  (`scripts/DESIGN-NOTES.md`, provider control plane). So the two staging
  cleanup guards stay two state machines.
- The audited Bearer clients already share `scripts/authenticated_http.py`
  and refuse every redirect (`scripts/DESIGN-NOTES.md`).
- Node programs run from their own file in a root-owned directory; the
  transaction consumers run as `python3 -Es <file>`. `runtime-release` acts
  as a library role: consumer roles copy
  `transport_runtime_transaction.py` next to their program
  (`ansible/roles/amneziawg/tasks/consumer-prepare.yml`), and two roles inline
  it into a program that runs from standard input
  (`ansible/roles/firewall/tasks/consumer-prepare.yml`,
  `ansible/roles/observability_agent/tasks/main.yml`).
- Pytest module basenames are unique across `tests/unit`, `scripts/tests` and
  `vpnd/tests` (`tests/CLAUDE.md`).
- The pull-request CI selector follows script consumers textually, by file name
  and by Python import name; a name built at run time is invisible to it, and
  main pushes do not use the graph (`scripts/CLAUDE.md`, `tests/CLAUDE.md`).
- `scripts/CLAUDE.md` has 294 lines; the cap in
  `tests/unit/test_agent_instructions.py` is 300.

### Measured state

| Measurement | Value at `e9e905c5` | Script |
|---|---|---|
| Top-level files in `scripts/` | 224 `.py`, 70 `.sh`, 8 other; 81 961 lines of code | M1 |
| Python names with a hyphen / without | 136 / 88 | M1 |
| Names in both spellings | `device_lifecycle`, `device_migration`, `operator_kit` | M1 |
| Existing packages under `scripts/` | `scripts/tasks/` (has `__init__.py`); no top-level marker | M1 |
| File classes | 195 entry, 49 entry+library, 47 library, 2 Ansible callback plugins, 1 test-only | M6 |
| `scripts/` files that Ansible copies to a node | 27 | M7 |
| Test files with `spec_from_file_location` | 208 (200 in `tests/unit`); 130 name `scripts/`, 116 name a role path | M2 |
| Loader placement in those files | 76 at module level, 96 in a helper function, 36 in a fixture; 23 set `sys.modules` | M2 |
| Test files that change `sys.path` / use `runpy` | 57 / 20 | M2 |
| Production files that load code by path or change `sys.path` | 39 in `scripts/`, 11 role files, 1 in `vpnd` | M2 |
| Atomic or private write helpers | operator: 26 in 21 files, 15 flag combinations; node: 17 in 14 files, 7 combinations | M3 |
| Rename + file fsync, no directory fsync | operator 8, node 11 | M3 |
| No fsync in the helper's own body | operator 7, node 2 (three of the nine delegate to a helper that does fsync, or swap a symlink) | M3 |
| JSON duplicate-key guards | operator 21 (19 texts, 5 shapes), node 16 (14 texts, 3 shapes) | M4 |
| No-redirect handlers | operator 8 (6 texts), node 6 (4 texts); the shared `authenticated_http.py` has 7 importers | M4 |
| Staging cleanup guards | 1578 and 1923 lines; 16 shared top-level names, 4 identical, the others 14 to 49 % similar (`rewind_plan_fd` 17 lines against 3) | M5 |
| Python files in `ansible/roles/*/files/` | 82 | M2 |

Two audit statements do not hold at this commit:

- `tests/conftest.py` does put `scripts/`, the repository root and `tests/` on
  `sys.path`. So tests already import underscore modules by name
  (`tests/unit/test_authenticated_http.py` does `from authenticated_http import …`).
  The missing shared loader concerns only hyphenated files and files that a
  test needs as a fresh copy.
- Three names, not one, exist in both spellings. Two pairs follow a
  deliberate convention: the hyphenated file is the command-line wrapper and
  the underscore file is its library (`device-lifecycle.py` imports
  `device_lifecycle`, `device-migration.py` imports `device_migration`).
  `operator-kit.py` and `operator_kit.py` are two different programs
  (`operator_kit` is the library of `operator-maintenance.py`); the similar
  names are confusing but not a defect.

The `-Es` flags of the node consumers ignore `PYTHONPATH`, so a node program
finds a helper only when the helper is in the program's own directory or is
inlined. No Make recipe, workflow, role or script runs a script with
`python3 -I` or `-P`, so every operator entry point has its own directory,
`scripts/`, first on `sys.path`. The real-VPS AWG executor is a third case: it
runs `scripts/real-vps-awg-nat-rotation.py` from a `git archive` of the whole
repository (`scripts/build-real-vps-awg-nat-source-bundle.sh`), so a package
import works there.

### Places that name a script path

A path in `scripts/` is an operator contract when any of these name it
(M6 counts distinct caller files; `inventory.md` has the per-file kinds):

| Caller kind | Files | Note |
|---|---|---|
| Makefile | 1 | 129 references; the cleanup guard is picked by `PROVIDER` in one recipe |
| Workflows and composite actions | 17 | |
| Cron installer, systemd units, tmpfiles | 3 | `scripts/install-operator-crons.sh` writes `./scripts/cron-log.sh` into the operator crontab, which outlives the checkout version |
| Pre-commit hooks | 1 | entry commands and one `files:` pattern that names `scripts/template_render.py` |
| Documents | 76 | runbooks, how-to and reference pages |
| Folder notes | 48 | `test_agent_instructions.py` fails when a cited path does not exist |
| Skills | 2 | |
| Ansible | 86 | delegated controller runs and node copies (27 files copied) |
| Terraform | 10 | exception root `apply.sh`/`plan.sh`, notes, policies |
| `vpnd` | 3 | |
| Contracts | 6 | JSON schemas name their validator |
| Ops repository template | 2 | `templates/ops-repo/` workflows; a private repository copies them |
| Tests | 353 | |
| Task records and OpenSpec changes | 369 | history; not changed by a move |
| Other scripts | 195 | run by path, import by name, or load by path |
| `scripts/select-ci-checks.py` | 0 by name | it derives consumers from file names and import names at run time |
| Renovate, Dependabot | 0 | no rule names `scripts/`; Dependabot watches the root `requirements*` files |

## Goals / Non-Goals

- Goal: one place for each safe primitive in operator code, with each
  deliberate difference as a parameter and each accidental difference removed.
- Goal: an importable package for new operator library code and the shared
  primitives, so that they are imported by name and not loaded by path.
- Goal: one shared test helper for loading a hyphenated entry point.
- Goal: no change to any entry-point path, Make target, option, output or exit
  code.
- Non-goal: rename or move any entry point, including the 136 hyphenated ones.
- Non-goal: move the 47 existing pure libraries (Q3).
- Non-goal: merge the two staging cleanup state machines.
- Non-goal: change node-deployed role files, or the 27 `scripts/` files that
  Ansible copies to a node, in this change.
- Non-goal: change `vpnd`, including `vpnd/src/vpnd/protected_file.py`.
- Non-goal: add packaging metadata, an install step or console scripts.
- Non-goal: move shell scripts or change `scripts/tasks/`.

## Decisions

### D1. Layout: libraries in one package, entry points stay (layout L1)

Four layouts were compared. The effect columns use the measurements above.

| | L0 flat module | L1 library package (recommended) | L2 `bin/` + `lib/` split | L3 installed package |
|---|---|---|---|---|
| Shape | add `scripts/safe_io.py`; nothing moves | add `scripts/opslib/` with `__init__.py`; the shared primitives and new library code go into it; existing libraries and entry points stay | entry points to `scripts/bin/`, libraries to `scripts/opslib/`, test harnesses to `scripts/harness/` | `pyproject.toml`, `python3 -m` or console-script entry points |
| Entry-point paths | unchanged | unchanged | all 244 entry paths change | all change; an install step is required |
| Operator contract | none | none | Makefile (129), 17 workflows, crontabs already installed on operator machines, ops repository template, 76 documents, 48 notes, 86 Ansible files, 10 Terraform files, 6 schemas | as L2, and the "no build step" decision breaks |
| Test loaders | unchanged | libraries import as `from opslib import x` through the existing `conftest.py` path; hyphenated entry points use the shared loader | every loader path changes | loaders become imports, after install |
| CI selector | unchanged | works without a selector change: package files start with `scripts/`; a module is found through importers that name it (`from opslib import safe_io` and `from . import safe_io` both yield `safe_io`); the selector already maps `__init__.py` to the package directory name; one selector test case for a package path is worth adding | all graph inputs change at once | needs a new consumer model |
| Hooks | none | the `files:` pattern for `template_render.py` changes only if that library moves | many entry commands change | many entry commands change |
| Generated docs (`docs-reference.py`) | none | none: it reads Make help text and the `vpnd` parser, which name entry points only | Make help text changes, regenerate | regenerate |
| `scripts/CLAUDE.md` (294/300) | none | one row in the subsystem table (295); the detail goes to `DESIGN-NOTES.md` | the whole note changes | the whole note changes |
| Renovate, Dependabot | none | none | none | Dependabot `pip` at `/` starts to read `pyproject.toml` |
| Node-copied files | none | stay at top level and do not import the package (D5) | must move with Ansible `src` paths | must stay outside the package |
| Fixes finding 11 | no | yes, in steps | yes, in one large step | yes, with a new install contract |

Decision: L1. It gives the shared code an import name and leaves every
operator contract as it is. L0 has the same path cost but gives new library
code no place apart from the entry points. L2 and L3 change several hundred files and installed
crontabs for no behaviour gain.

Package name: `opslib` (Q1). It must not
match a module in the standard library, in `requirements.txt` or in `vpnd`,
and no test module may have the basename `opslib.py`. It is unused today.

Import rule: an entry point does `from opslib import safe_io`. This works
because Python puts the script's own directory first on `sys.path`. Tests get
the same path from `tests/conftest.py`. A library inside the package imports
its siblings relatively (`from . import safe_io`).

### D2. Safe write primitive: the durable behaviour is the floor

M3 helpers, one row per behaviour. "Deliberate" needs a reason in code, a
comment or a folder note; otherwise the verdict is "accidental".

| Behaviour | Variants found | Verdict | `opslib.safe_io` |
|---|---|---|---|
| Temporary name | random exclusive name (`mkstemp`, `NamedTemporaryFile`, `O_EXCL` with a random token) in almost all; `.news-<pid>` with a sweep of leftovers in the node model-news writer | random name: correct. PID name: deliberate (single-writer unit, comment says so), node-only | always a random exclusive name in the target directory |
| File mode | 0600 in most operator helpers; 0640 in two node exporters whose textfile group reads the file; 0600 in two exporters that run as the reader; umask 0027 for the model-news page that nginx reads through the group; no explicit mode after `mkstemp` in `transport_egress_kernel.py` (0600 by default) | 0640 and umask: deliberate (reader is another account, unit comments say so); implicit 0600: accidental in form, correct in effect | `mode` parameter, default `0o600`, set with `fchmod` on the descriptor before publication |
| File fsync before publication | absent in `atomic_json` of four liveness monitors (`monitor-protocol-liveness.py`, `protocol-liveness.py`, `reality_target_monitor.py`, `snell-refinement.py`), and in `_write_private` of `ops_deploy_inputs.py` and `porkbun-import-blocks.py` | accidental: no comment or note gives a reason, and the monitors keep durable state | always |
| Directory fsync after publication | present in 11 helpers; absent in 8 operator and 11 node helpers that rename | accidental; harmless for node exporters that rewrite the file each cycle | always |
| Publication | replace by `os.replace` (most); no-replace by `os.link` (`staging_lifecycle.py`, `replace=False`); create in place with `O_EXCL` (`_private_write_new` in both cleanup guards, `_write_private_at`, `ops_deploy_inputs.py`); rewrite of the same inode (`_rewrite_private_inode`, Vultr guard); truncate in place (`porkbun-import-blocks.py`); symlink swap (`_atomic_link`, node) | no-replace and create-new: deliberate (evidence and claims must not overwrite; notes: "no-replace publication", "reserved evidence inode"); inode rewrite: deliberate (the journal binds the inode); symlink swap: deliberate, node-only; truncate in place: accidental (a crash leaves a partial file) | `publish="replace"` or `"no-replace"`; a second function `create_private` for create-new; inode rewrite and symlink swap stay with their callers |
| Parent anchoring | path-based in most; path-based after a checked directory chain in `observability-staging-acceptance.py`; descriptor-anchored with a checked directory chain in `observability-contract.py`, `prepare-observability-staging.py`, both cleanup guards, `staging_lifecycle.py` | deliberate: these write into directories that an attacker could swap | optional `dir_fd` parameter; the caller keeps its own chain checks |
| Symlink refusal | `O_NOFOLLOW` in 13 helpers | accidental where absent: an in-place open without it follows a planted link | always on every open of a target or parent |
| Existing-target admission | some refuse an existing target that is not a regular, owned, single-link 0600 file (`observability-staging-acceptance.py`) | deliberate where the path comes from the operator | stays in the caller |
| Return value | `None`; `(st_dev, st_ino)` in `staging_lifecycle.py` | deliberate (the journal binds the inode) | return the `os.stat_result` of the published file |
| Size limit, parent creation | `MAX_BYTES` in `staging_lifecycle.py`; `mkdir(parents=True, mode=0o700)` in several | caller concerns | not in the module |
| Cleanup on failure | most unlink the temporary file in `finally` | correct | always |

Signature sketch (final names in the first implementation step):

```python
def write_private(path: Path, data: bytes, *, mode: int = 0o600,
                  publish: Literal["replace", "no-replace"] = "replace",
                  dir_fd: int | None = None) -> os.stat_result: ...
def create_private(path: Path, data: bytes, *, mode: int = 0o600,
                   dir_fd: int | None = None) -> os.stat_result: ...
```

Rejected: a `durable=False` switch. No caller has a reason to skip fsync, and
the cost is one extra `fsync` per write on the operator machine.

### D3. JSON duplicate-key refusal

| Behaviour | Variants found (M4) | Verdict | `opslib.safe_io` |
|---|---|---|---|
| Error type | `ValueError` in 10 operator and 10 node guards; a tool error class in the others (`ProbeError`, `MigrationRefused`, `RecoveryError`, `Refusal`, …) | deliberate: each tool maps its error class to its refusal category and exit code | `error` parameter, default `ValueError` |
| Key in the message | 6 operator and 5 node guards put the key in the message | accidental: keys can be device or target names, and reports carry categories and counts, never names | never |
| Body shape | 5 operator shapes, 3 node shapes | the shapes differ in loop form only | one body |

API: `unique_object(pairs, *, error=ValueError)` for `object_pairs_hook`, and
`load_strict_json(raw: bytes, *, error=ValueError)`.

### D4. No-redirect opener: extend the existing shared module

| Behaviour | Variants found (M4) | Verdict | Shared code |
|---|---|---|---|
| Refusal form | `return None`, so `urllib` raises `HTTPError` for the 3xx (3 operator, 3 node); raise a tool error (5 operator, 3 node) | the form is accidental: both refuse; the error class is deliberate (refusal category) | `authenticated_http.NoRedirect` and `open_no_redirect` get `error` and `message` parameters; `None` keeps today's `HTTPError` |
| Scope | 8 operator handlers outside `authenticated_http.py`; 7 importers of it | | `authenticated_http.py` moves to `opslib/authenticated_http.py` with its 7 importers and its test in one step |

### D5. Node-deployed code stays apart in this change

Node programs are deployed one by one and run with `python3 -Es`. Three ways
exist to share a helper with them:

| Option | How the helper reaches the node | Cost |
|---|---|---|
| A. Library role | the helper lives in `ansible/roles/runtime-release/files/` and each install task copies it next to the program, as `transport_runtime_transaction.py` is today | every install task, unit `ReadOnlyPaths`, helper ownership check list (`ansible/roles/transport-egress/tasks/helper-authority.yml`) and restart handler changes; programs that run from standard input need the inline workaround; a helper change restarts every consumer |
| B. Copied file with a digest check | each role keeps a byte copy in its `files/`; a unit test compares each copy with `scripts/opslib/safe_io.py` | no node change; a correction needs one edit per copy, but the test shows every copy that is late |
| C. Leave apart | each program keeps its own helper | no change; differences stay; the M3 table records which are deliberate |

Decision for this change: C. The 0640/0600 exporter modes and the model-news
umask are deliberate per unit, so a shared node helper would need the same
parameters, and no node copy has a known defect. B is not planned (Q4). The
27 node-copied files in `scripts/` (`inventory.md`) follow the same rule: they
do not import `opslib`, because Ansible copies them alone. So do the files that
Ansible sends to a node with `ansible.builtin.script` (`backup-configure.py`,
`awg_uplink.py`, `verify-public-listeners.py`, `verify-ssh-listeners.py`),
which the inventory lists as entry points only. The same applies to
`real-vps-awg-nat.py`: the `real-vps-awg-nat` workflow and
`install-real-vps-awg-nat-local.sh` install it alone as
`/usr/local/libexec/ripdpi-real-vps-awg-nat` and run it there.
`tests/unit/test_safe_io.py` refuses an `opslib` import in every `scripts/`
file that an Ansible file names with a controller-relative `../scripts/` path,
directly or through a literal `loop`, and in every `scripts/*.py` file that an
`install` command in a workflow or a `scripts/*.sh` file copies; a node-side
path such as `/opt/…/current/scripts/` does not count, because that tree is a
deployed checkout. The inventory's node-copied mark on
`recovery.py` is wrong: it is a controller script that imports sibling
libraries.

### D6. Shared test loader

Add `tests/script_loader.py` (a helper module, not a test module; `tests/` is
on `sys.path` through `conftest.py`):

```python
def load_script(relative: str, *, name: str | None = None, register: bool = False) -> ModuleType:
    """Execute one repository file as a fresh module; register it in sys.modules only on request."""
```

A plain function, not only a fixture, because 76 files load at module level.
Each call returns a fresh module, as every loader does today, so a
`monkeypatch` in one file does not reach another. `register=True` covers the
23 files that put the module in `sys.modules` (dataclasses and pickling need
it). Child processes that a test starts with an inline script (for example the
interrupted-write cases in `tests/unit/test_staging_cleanup_guard.py`) keep
their own two-line loader, because they run outside pytest.

Before (`tests/unit/test_staging_cleanup_guard.py`):

```python
REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPT = REPO_ROOT / "scripts/staging-cleanup-guard.py"
SPEC = importlib.util.spec_from_file_location("staging_cleanup_guard", SCRIPT)
assert SPEC and SPEC.loader
guard = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(guard)
```

After:

```python
from script_loader import load_script

guard = load_script("scripts/staging-cleanup-guard.py")
```

A library that moves into `opslib` needs no loader: its tests change to
`from opslib import <module>` in the same step as the move.

### D7. Notes

The package gets no new `CLAUDE.md`: its one non-obvious rule (node-copied
files must not import it) goes into a new `scripts/DESIGN-NOTES.md` section,
and `scripts/CLAUDE.md` gets one table row that points to it (295 of 300
lines). The module docstring states the floor and the parameters.

## Contracts and ownership

- Entry-point paths in `scripts/` (244 files: entry and entry+library) stay
  the same. Every caller kind in the table above keeps working without an
  edit.
- `opslib` is an operator-side import name. Node-copied files and role files
  do not import it.
- `authenticated_http` keeps its behaviour; its import path changes from
  `authenticated_http` to `opslib.authenticated_http` in the step that moves it.
- No Terraform root, Ansible role, secrets schema, client contract or `vpnd`
  surface changes.

## Risks / Trade-offs

- A step that adds directory fsync to a monitor run every two minutes adds one
  `fsync` per write → negligible on the operator machine; no node code
  changes.
- A helper replaced by `write_private` can lose a deliberate property that the
  M3 table missed → each migration step lists the old helper's flags, keeps a
  test that observes the published file (mode, content, no leftover temporary,
  refusal of a planted symlink) and names any property it drops.
- A moved library breaks a caller that loads it by path or names it in a
  note → the step greps for the file name across the repository, and
  `test_agent_instructions.py` fails on a stale cited path.
- Sibling changes edit `scripts/` today → each step starts from fresh
  `origin/main` after the open pull requests that touch its files merge, and
  lists its exact files so two writers never share a file.
- The CI selector can miss a consumer that builds a name at run time → main
  pushes do not use the graph, so the full lanes still run after merge.

## Migration Plan

Each step is one pull request from fresh `origin/main`, owns only the files it
lists, keeps every check green, and can be reverted alone. A step that edits a
file of another open change waits for that change to merge.

1. **Package and safe-I/O module (first step).** Files:
   `scripts/opslib/__init__.py`, `scripts/opslib/safe_io.py`,
   `tests/unit/test_safe_io.py`, `scripts/DESIGN-NOTES.md` (new section),
   `scripts/CLAUDE.md` (one table row), and this change's `tasks.md` and
   `verification.md`. No caller changes. Check:
   `python3 -m pytest tests/unit/test_safe_io.py tests/unit/test_agent_instructions.py`.
   The tests observe a real file system: published mode and bytes, no leftover
   temporary on success and on an injected write error, refusal of a symlink
   target and of a symlink parent, no-replace refusal of an existing name,
   `create_private` refusal of an existing name, duplicate-key refusal with the
   caller's error class and without the key in the message.
2. **Shared test loader.** Files: `tests/script_loader.py` and the tests of
   three hyphenated scripts that no open change owns. Check: those test files.
3. **Liveness monitor writes.** `monitor-protocol-liveness.py`,
   `protocol-liveness.py`, `reality_target_monitor.py`, `snell-refinement.py`
   and their tests use `write_private` (gains file and directory fsync).
4. **Operator private writes.** `ops_deploy_inputs.py` (`create_private`),
   `porkbun-import-blocks.py` (`write_private`, ends the in-place truncate),
   `observability-staging-acceptance.py` and their tests. Two files of the
   first plan stay: Ansible runs `backup-configure.py` on the node with
   `ansible.builtin.script` (D5), and `_atomic_write` in
   `observability-contract.py` already meets the floor and checks the parent
   chain and the target again between the write and the rename, which
   `write_private` cannot do.
5. **Real-VPS AWG evidence writers.** `atomic` in
   `real-vps-awg-nat-rotation.py` (`write_private`) and its tests. The
   sentinel runs it from a full source checkout
   (`/opt/ripdpi-real-vps-awg-nat/current/scripts/`), so the import works.
   Two files of the first plan stay: `real-vps-awg-nat.py` is installed alone
   as the lane runner (D5), and `real-vps-awg-nat-server.py` is node-copied.
6. **Staging guards and lifecycle primitives.** `staging-cleanup-guard.py`,
   `vultr-staging-cleanup-guard.py`, `staging_lifecycle.py`,
   `prepare-observability-staging.py`, `retire-unbound-staging-client.py` and
   their tests. Only the write primitives change; the two state machines stay
   separate. `safe_io` has no file-read primitive, so the reads stay. Their
   JSON parsers stay too: they have no duplicate-key guard, and step 7 moves
   only the guards that exist. The parsers of `staging_lifecycle.py`, the
   retirement input files and the prepared staging inputs compare the
   parsed document with its canonical bytes, which refuses a repeated key.
   Create-new writers use
   `create_private`; `staging_lifecycle._atomic` and the materialized output
   use `write_private`, and the output keeps its existing-target check. Three
   writers stay: `_rewrite_private_inode` (the journal binds the inode),
   `_publish_transition_journal` (crash recovery reads its fixed `.pending`
   name), and `_atomic_replace` in the retirement client (it checks the
   expected content again between the write and the rename). A failed
   create-new write now removes the file only while the name still holds it
   and keeps the original error; before, the guards moved it to a tombstone
   name and reported a cleanup failure. A file left behind still makes the
   next create fail closed.
7. **Duplicate-key guards in operator code**, in batches of at most six files
   by subsystem, each with its tests. Batch 1 (deploy and Tailnet):
   `deploy-controller.py`, `tailnet-network-promotion.py`, `ssh-ownership.py`
   and `sshd-promotion-proof.py`; `bootstrap-tailnet.py` and
   `staging-tailnet-recovery.py` use the hook through `deploy-controller.py`.
   Batch 2 (device lifecycle and migration): the three `device_lifecycle_*`
   and the three `device_migration*` modules. Only two have a guard of their
   own: `device_lifecycle_publishers.py` and `device_migration_receipt.py`;
   the other modules import the receipt guard. `device_lifecycle_probe_worker.py`
   keeps its guard, because `device_lifecycle_io.py` sends its source to the
   node. Batch 3 (fleet):
   `fleet-maintenance.py`, `fleet_inspection.py`, `fleet_rotation.py`,
   `maintenance_catalog.py`, `install_liveness_sentinel.py` and
   `network-exposure-review-controller.py`. `fleet-maintenance.py` and
   `maintenance_catalog.py` import the `recovery_io.py` guard (batch 5).
   `fleet_inspection.py` keeps its guard, because three scripts send its
   whole source to the node. Batch 4 (operator):
   `operator-context.py`, `operator-kit.py`, `operator-schedule.py`,
   `operator_private.py`, `ops_deploy_inputs.py` and
   `prepare-disposable-promotion-intent.py`. The first three import the
   `recovery_io.py` guard (batch 5). Batch 5: `observability-contract.py`,
   `prepare-observability-pki.py` and `recovery_io.py`. The callers of the two
   observability guards catch the `ValueError` and report their own fixed
   message; `recovery_io.unique` keeps its `duplicate-key` category for its
   five importers. Rules: a guard whose
   error text is a reported category keeps that category. Where the caller
   catches the `ValueError` and raises its own category, the shared function
   replaces the guard. Where the guard raises the category itself, a small
   wrapper calls the shared function and raises that category. A file that
   runs outside the checkout keeps its own guard (the `opslib` guard test
   refuses the import, also for a file whose source a script reads and sends
   to a host). A program text that a script sends to a node, such as the status
   validator in `deploy-controller.py`, keeps its own guard.
8. **No-redirect handlers.** Move `authenticated_http.py` into `opslib`
   with its 7 importers and its test; add the `error` parameter; move the
   8 other operator handlers to it. Six move: `ci-orphan-sweep.py`,
   `ci_tailnet_api.py`, `observability-staging-acceptance.py` (its provider
   handler), `observability-staging-cleanup.py`, `operator-kit.py` and
   `staging-cleanup-guard.py`. `backup-storage-grant.py` and
   `wait-public-tls-dns.py` keep their handlers, because an Ansible task names
   them with a `../scripts/` path and the `opslib` guard test refuses the
   import there. Handlers inside program text sent to a node also stay.

Rollback: revert the step's pull request. No step changes a runtime contract,
so no host or operator action is needed.

Out of scope: entry-point renames or moves, moves of the 47 existing
libraries (Q3), a bulk move of test loaders (Q6), shell scripts, the 27
node-copied `scripts/` files and all `ansible/roles/*/files/` programs (Q4), merging
the two cleanup state machines, `vpnd`, packaging metadata, `scripts/tasks/`,
and changes to the selector's graph model beyond one test case.

## Decisions on the open questions

The owner delegated the six questions (2026-11-30). The decisions follow the
measurements above; each one keeps the change small and leaves every operator
contract as it is.

- Q1. Package name: `opslib`. No module, distribution or file of that name
  exists in the repository, the standard library, `requirements.txt` or the
  installed environment, and the name says what the package holds.
- Q2. Layout: L1. It costs one `__init__.py` more than L0, keeps every entry
  path, and gives new library code a place apart from the 244 entry points.
- Q3. Scope: the shared primitives only (steps 1 to 8). New shared operator
  library code goes into `opslib`; the 47 existing libraries stay. Moving them
  changes 232 files (437 references, measured with the M6 file list), the
  device pairs are a deliberate wrapper and library convention, and a move
  changes no behaviour. The former step 9 is removed.
- Q4. Node code: C, leave apart. B is not planned: node helpers differ in
  deliberate per-unit modes, and no node copy has a known defect. A durability
  gap found in a node helper is fixed in that role with its Molecule check.
- Q5. Floor: accepted. Every `write_private` and `create_private` call
  fsyncs the file and the directory, opens with `O_NOFOLLOW`, and removes its
  temporary file on failure; no parameter turns this off. A duplicate-key
  error never contains the key. Inode rewrite and symlink swap stay with their
  callers.
- Q6. Test loaders: step 2 moves three tests; any other test moves to
  `load_script` only when it changes for another reason. A bulk move changes
  208 files for no behaviour gain and collides with every open change that
  edits a test. The former step 10 is removed.

## Appendix: measurement scripts

Run each with `python3 <file>` from the repository root. They read tracked
files only; they read no secret, state or inventory file.

### M1 — inventory of `scripts/`

```python
import pathlib, subprocess
files = subprocess.run(["git", "ls-files", "scripts"], capture_output=True, text=True, check=True).stdout.split()
top = [pathlib.Path(f) for f in files if f.count("/") == 1]
py = [p for p in top if p.suffix == ".py"]
sh = [p for p in top if p.suffix == ".sh"]
lines = sum(len(p.read_text(errors="replace").splitlines()) for p in py + sh)
hyphen = [p for p in py if "-" in p.stem]
plain = {p.stem for p in py if "-" not in p.stem}
print(f"py={len(py)} sh={len(sh)} other={len(top) - len(py) - len(sh)} lines={lines}")
print(f"hyphen={len(hyphen)} plain={len(plain)}")
print("both spellings:", sorted({p.stem.replace('-', '_') for p in hyphen} & plain))
print("subdirectories:", sorted({f.split('/')[1] for f in files if f.count('/') > 1}),
      "top-level __init__.py:", pathlib.Path("scripts/__init__.py").exists())
```

### M2 — how tests and production code load scripts

```python
import collections, re, subprocess

def tracked(*pats):
    return subprocess.run(["git", "ls-files", "--", *pats], capture_output=True, text=True, check=True).stdout.split()

tests = tracked("tests/*.py", "scripts/tests/*.py", "vpnd/tests/*.py")
count, shape = collections.Counter(), collections.Counter()
for f in tests:
    s = open(f, errors="replace").read()
    count["spec_from_file_location"] += "spec_from_file_location" in s
    count["sys.path change"] += bool(re.search(r"sys\.path\.(insert|append)|sys\.path\s*=", s))
    count["runpy"] += bool(re.search(r"\brunpy\b", s))
    if "spec_from_file_location" not in s:
        continue
    count["  in tests/unit"] += f.startswith("tests/unit/")
    count["  name scripts/"] += bool(re.search(r"""["']scripts["'/]|scripts/""", s))
    count["  name a role path"] += bool(re.search(r"""["']roles["'/]|roles/""", s))
    count["  set sys.modules"] += "sys.modules[" in s
    shape["fixture" if re.search(r"@pytest\.fixture[^\n]*\ndef [^\n]*\n(?:[^\n]*\n){0,8}?[^\n]*spec_from_file_location", s)
          else "module level" if re.search(r"^\S[^\n]*spec_from_file_location", s, re.M) else "helper function"] += 1
print(f"test files: {len(tests)}", dict(count), dict(shape))
print("conftest sys.path:", [l.strip() for l in open("tests/conftest.py") if "sys.path.insert" in l])
prod = [f for f in tracked("scripts/*.py", "ansible/roles/*/files/*.py", "vpnd/src/*.py") if "/tests/" not in f]
by_path = [f for f in prod if re.search(r"spec_from_file_location|sys\.path\.(insert|append)|\brunpy\b", open(f).read())]
print("production loaders:", dict(collections.Counter(f.split("/")[0] for f in by_path)),
      "role files:", len(tracked("ansible/roles/*/files/*.py")))
```

### M3 — write helpers and their behaviour flags

```python
"""Flags come from the helper's own body; a delegating helper shows fewer. Add -v to list helpers."""
import ast, collections, re, subprocess, sys

def tracked(*pats):
    return subprocess.run(["git", "ls-files", "--", *pats], capture_output=True, text=True, check=True).stdout.split()

GROUPS = {"operator": [f for f in tracked("scripts/*.py", "vpnd/src/*.py") if "/tests/" not in f],
          "node": tracked("ansible/roles/*/files/*.py", "ansible/roles/*/templates/*.py.j2")}
NAME = re.compile(r"atomic|write.*private|private.*write", re.I)
def flags(src):
    dir_sync = bool(re.search(r"O_DIRECTORY|os\.open\([^)]*(parent|dirname|directory|dir_fd|\bdir\b)", src))
    return tuple(k for k, v in (
        ("fsync-file", len(re.findall(r"os\.fsync\(", src)) - dir_sync > 0),
        ("fsync-dir", dir_sync),
        ("rename", bool(re.search(r"os\.(replace|rename)\(|\.(replace|rename)\(\s*\w", src))),
        ("link-no-replace", bool(re.search(r"os\.link\(", src))),
        ("explicit-mode", bool(re.search(r"0o[0-7]{3}|chmod\(|mode\s*=", src))),
        ("O_NOFOLLOW", "O_NOFOLLOW" in src),
        ("exclusive-temp", bool(re.search(r"O_EXCL|mkstemp|NamedTemporaryFile", src)))) if v)

for group, files in GROUPS.items():
    rows = []
    for f in files:
        text = open(f, errors="replace").read()
        lines = text.splitlines()
        for node in ast.walk(ast.parse(re.sub(r"\{[{%#].*?[%}#]\}", "0", text) if f.endswith(".j2") else text)):
            if isinstance(node, ast.FunctionDef) and NAME.search(node.name):
                rows.append((f, node.lineno, node.name, flags("\n".join(lines[node.lineno - 1: node.end_lineno]))))
    combos = collections.Counter(r[3] for r in rows)
    no_dir = sum("rename" in r[3] and "fsync-file" in r[3] and "fsync-dir" not in r[3] for r in rows)
    none = sum("fsync-file" not in r[3] and "fsync-dir" not in r[3] for r in rows)
    print(f"{group}: {len(rows)} helpers in {len({r[0] for r in rows})} files, {len(combos)} combinations; "
          f"rename+file fsync without directory fsync: {no_dir}; no fsync: {none}")
    for combo, n in combos.most_common():
        print(f"  {n:2d} {'+'.join(combo) or '(none)'}")
        if "-v" in sys.argv:
            print("".join(f"       {r[0]}:{r[1]} {r[2]}\n" for r in rows if r[3] == combo), end="")
```

### M4 — duplicate-key guards and redirect handlers

```python
"""texts: source text compared; shapes: identifiers and string constants erased."""
import ast, collections, re, subprocess

def tracked(*pats):
    return subprocess.run(["git", "ls-files", "--", *pats], capture_output=True, text=True, check=True).stdout.split()

GROUPS = {"operator": [f for f in tracked("scripts/*.py", "vpnd/src/*.py") if "/tests/" not in f],
          "node": tracked("ansible/roles/*/files/*.py", "ansible/roles/*/templates/*.py.j2")}
def text(fn):
    return "\n".join(ast.unparse(fn).splitlines()[1:])
def shape(fn):
    return re.sub(r"'[^']*'", "_", ast.dump(ast.Module(body=fn.body, type_ignores=[]), annotate_fields=False))
def refusal(fn):
    raised = {ast.unparse(n.exc).split("(")[0] for n in ast.walk(fn) if isinstance(n, ast.Raise) and n.exc}
    keyed = any(isinstance(n, ast.Raise) and re.search(r"\bkey\b|name", ast.unparse(n)) for n in ast.walk(fn))
    return ("raise " + "/".join(sorted(raised)) if raised else "return None") + (", names the key" if keyed else "")

for group, files in GROUPS.items():
    found = {"duplicate-key guards": [], "redirect handlers": []}
    for f in files:
        src = open(f, errors="replace").read()
        hooks = set(re.findall(r"object_pairs_hook\s*=\s*(\w+)", src))
        for node in ast.walk(ast.parse(re.sub(r"\{[{%#].*?[%}#]\}", "0", src) if f.endswith(".j2") else src)):
            if isinstance(node, ast.FunctionDef) and node.name in hooks:
                found["duplicate-key guards"].append(node)
            if isinstance(node, ast.FunctionDef) and node.name == "redirect_request":
                found["redirect handlers"].append(node)
    for label, fns in found.items():
        print(f"{group} {label}: {len(fns)}, {len({text(f) for f in fns})} texts, {len({shape(f) for f in fns})} shapes; "
              f"refusals {dict(collections.Counter(refusal(f) for f in fns).most_common())}")
```

### M5 — the two staging cleanup guards

```python
import ast, difflib

def functions(path):
    text = open(path).read()
    lines = text.splitlines()
    return len(lines), {n.name: "\n".join(lines[n.lineno - 1: n.end_lineno])
                        for n in ast.parse(text).body if isinstance(n, (ast.FunctionDef, ast.ClassDef))}

(a_len, a), (b_len, b) = functions("scripts/staging-cleanup-guard.py"), functions("scripts/vultr-staging-cleanup-guard.py")
shared = sorted(a.keys() & b.keys())
print(f"lines {a_len} / {b_len}; shared names {len(shared)}; identical {[n for n in shared if a[n] == b[n]]}")
for n in shared:
    if a[n] != b[n]:
        print(f"  {n:28s} {a[n].count(chr(10)) + 1:4d} vs {b[n].count(chr(10)) + 1:4d} lines, "
              f"similarity {difflib.SequenceMatcher(None, a[n], b[n]).ratio():.0%}")
```

### M6 — classification of every file in `scripts/`

```python
"""Usage: python3 m6.py [--markdown]. See inventory.md for the class definitions."""
import collections, re, subprocess, sys

def git(*args):
    return subprocess.run(["git", *args], capture_output=True, text=True, check=True).stdout

files = git("ls-files").split()
modes = {line.split()[3]: line.split()[0] for line in git("ls-files", "-s", "scripts").splitlines()}
targets = [f for f in files if f.count("/") == 1 and f.startswith("scripts/") and f.endswith((".py", ".sh"))]
names = {f[8:]: f for f in targets}
stems = {f[8:-3]: f for f in targets if f.endswith(".py") and "-" not in f}
RULES = [
    ("make", lambda p: p == "Makefile" or p.endswith(".mk")),
    ("ci", lambda p: p.startswith((".github/workflows/", ".github/actions/"))),
    ("hooks", lambda p: p == ".pre-commit-config.yaml"),
    ("scheduler", lambda p: p.startswith(("scripts/systemd/", "scripts/tmpfiles.d/")) or "cron" in p),
    ("tests", lambda p: p.startswith(("tests/", "scripts/tests/", "vpnd/tests/"))),
    ("skills", lambda p: p.startswith((".agents/", ".claude/", ".github/skills/"))),
    ("planning", lambda p: p.startswith(("openspec/", "docs/tasks/"))),
    ("notes", lambda p: p.rsplit("/", 1)[-1] in ("CLAUDE.md", "AGENTS.md", "DESIGN-NOTES.md")),
    ("docs", lambda p: p.endswith(".md") or p.startswith("docs/")),
    ("ansible", lambda p: p.startswith("ansible/")),
    ("vpnd", lambda p: p.startswith("vpnd/")),
    ("sibling", lambda p: p.startswith("scripts/")),
    ("terraform", lambda p: p.startswith("terraform/")),
]
def kind(p):
    return next((label for label, test in RULES if test(p)), "other:" + p.split("/")[0])

TOKEN = re.compile(r"[A-Za-z0-9_.-]+\.(?:py|sh)(?![\w-])")
IMPORT = re.compile(r"^\s*(?:from\s+(\w+)\s+import|import\s+(\w+))", re.M)
callers, texts = collections.defaultdict(set), {}
for path in files:
    try:
        texts[path] = text = open(path, encoding="utf-8").read()
    except (UnicodeDecodeError, OSError):
        continue
    for t in set(TOKEN.findall(text)):
        if (f := names.get(t.rsplit("/", 1)[-1])) and f != path:
            callers[f].add((path, "path"))
    if path.endswith((".py", ".py.j2")):
        for mod in {a or b for a, b in IMPORT.findall(text)}:
            if (f := stems.get(mod)) and f != path:
                callers[f].add((path, "import"))

OPERATOR = {"make", "ci", "scheduler", "docs", "skills", "hooks", "vpnd", "ansible", "terraform"}
rows = []
for f in sorted(targets):
    text, base, refs = texts[f], f[8:], callers[f]
    kinds = collections.Counter(kind(p) for p, _ in refs)
    def loads(p, how):
        if kind(p) not in ("sibling", "ansible", "vpnd"):
            return False
        if how == "import":
            return True
        if f.endswith(".sh"):
            return re.search(r"(?m)^\s*(source|\.)\s+\S*" + re.escape(base), texts[p]) is not None
        return "spec_from_file_location" in texts[p]
    loaders = sorted({p for p, how in refs if loads(p, how)})
    runnable = f.endswith(".sh") or "__main__" in text or modes.get(f) == "100755"
    entry = runnable and (bool(OPERATOR & kinds.keys())
                          or any(how == "path" and kind(p) == "sibling" for p, how in refs))
    cls = ("entry+library" if entry and loaders else "entry" if entry else "library" if loaders
           else "test-only" if kinds and set(kinds) <= {"tests", "planning", "notes"}
           else "other" if kinds else "unreferenced")
    rows.append((base, cls, kinds, loaders))

if "--markdown" in sys.argv:
    print("| File | Class | Callers (kind:files) | Loaded by (production) |\n|---|---|---|---|")
    for base, cls, kinds, loaders in rows:
        shown = ", ".join("`" + p.removeprefix("scripts/") + "`" for p in loaders[:3])
        more = f" +{len(loaders) - 3}" if len(loaders) > 3 else ""
        print(f"| `{base}` | {cls} | {', '.join(f'{k}:{n}' for k, n in sorted(kinds.items()))} | {shown}{more} |")
else:
    print("classes:", dict(collections.Counter(r[1] for r in rows).most_common()))
    every = {p for f in targets for p, _ in callers[f]}
    print("distinct files that name a script, by kind:",
          dict(collections.Counter(kind(p) for p in every).most_common()))
```

### M7 — `scripts/` files that Ansible copies to a node

```python
"""A file counts when an Ansible file names it in a node path, or within 12 lines
after a copy task, a file lookup or a src key, outside a delegate_to block."""
import re, subprocess

def tracked(*pats):
    return subprocess.run(["git", "ls-files", "--", *pats], capture_output=True, text=True, check=True).stdout.split()

names = {f[8:] for f in tracked("scripts/*.py", "scripts/*.sh") if f.count("/") == 1}
SHIP = re.compile(r"ansible\.builtin\.copy|^\s*copy:|lookup\(\s*'(ansible\.builtin\.)?file'|src:")
shipped = {}
for f in tracked("ansible/*.yml", "ansible/*.yaml", "ansible/*.j2"):
    lines = open(f, errors="replace").read().splitlines()
    for i, line in enumerate(lines):
        for n in names:
            if n not in line:
                continue
            window = "\n".join(lines[max(0, i - 12): i + 1])
            if re.search(r"/usr/local/\S*" + re.escape(n), line) or (SHIP.search(window) and "delegate_to" not in window):
                shipped.setdefault(n, set()).add(f.split("/")[2] if f.startswith("ansible/roles/") else f)
print(f"{len(shipped)} scripts/ files are copied to nodes:")
for n in sorted(shipped):
    print(f"  {n}: {', '.join(sorted(shipped[n]))}")
```

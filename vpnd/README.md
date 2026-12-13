# vpnd

Convenience CLI for [vpn-deploy](../).

`vpnd` is a Python 3.12 front door for the existing Makefile, Terraform roots,
Ansible playbooks and SOPS-encrypted secrets. Make and `scripts/` remain the
canonical operator surface. The command definition in
[`src/vpnd/cli.py`](src/vpnd/cli.py) drives parsing, help, completions and man
pages. Design decisions live in [`docs/decisions/`](../docs/decisions/README.md).

## Install

**Installation contract break:** releases now ship Python wheels and offline
wheel bundles instead of native executable binaries. Python 3.12 is required
on the operator machine. Linux and macOS x86_64/arm64 remain supported.

Download and inspect the repository installer, then run it with a writable
prefix:

```bash
PREFIX="$HOME/.local" bash scripts/install-vpnd.sh
"$HOME/.local/bin/vpnd" --version
```

The installer checks the bundle checksum and retains the existing optional
GitHub provenance policy: `gh attestation verify` is required when `gh` is
available and `VPND_SKIP_ATTESTATION` is unset; absent `gh` produces a warning.
Root installation requires explicit `ALLOW_ROOT=1`.

Each `vpnd-<target>.tar.gz` contains the application wheel, exact hash-locked
runtime wheels, `requirements.txt`, `MANIFEST.json` and the verified installer.
Installation creates an isolated environment under `PREFIX/lib/vpnd/releases`,
uses offline pip installation, checks dependency closure and resources, and
then publishes the launcher and man pages. Failed or interrupted publication
restores the previous command and pages. Prior verified environments remain
available for whole-release recovery.

The release also supplies `vpnd-X.Y.Z-py3-none-any.whl` and
`vpnd-X.Y.Z.tar.gz`. Templates, reviewed tracked documentation and generated
manuals are package resources. The five runtime packages are PyYAML, Jinja2,
MarkupSafe, qrcode and tomli-w; their pins/hashes live in `requirements.txt`
inside this directory. Source, reviewed license-file hashes and allowed SPDX
licenses are checked by `dependency-policy.json` and the dependency gate.

## Develop

From the repository root, use the pinned toolchain and hash-locked tooling:

```bash
mise install
mise exec -- python3 -m pip install --require-hashes --no-deps -r requirements.txt
mise exec -- python3 scripts/vpnd-cli.py --help
make vpnd-test vpnd-lint
make vpnd-package-check vpnd-dependency-check
```

`vpnd-test` runs the complete pytest suite and fails when a case is skipped.
The package gate builds
reproducible wheel/source artifacts and exercises a real isolated installation
outside the checkout.

For mutation checks, stage new inputs and run `make vpnd-mutants`. The wrapper
uses a disposable tracked working-tree copy with sibling docs, fixtures and
scripts. `pyproject.toml` defines the mutation scope. Empty, incomplete,
uncovered, timed-out or technically failed runs fail; exit 2 denotes verified
completed results containing survivors. Reports are retained per invocation
under `vpnd/mutants/`. See [testing guidance](../docs/reference/testing.md).

## Use

Use the command that owns the change.

| Command | Purpose |
|---|---|
| `deploy` | Confirm and run the ordered deployment pipeline with cleanup |
| `reconverge` | Resolve exact inventory hosts and run dry-run/deploy/verify |
| `share` | Publish a private recipient page for the selected format |
| `device` | Create a request for issue, refresh, rotation, replacement or revocation |
| `operation` | Plan, prepare, run, resume, inspect or verify a device request |
| `recovery` | Run, resume or inspect a recovery manifest |
| `node` | Provision, replace or retire a node |
| `doctor` | Resilient diagnostics, redacted AI prompt, clipboard or archive |
| `probe` | P0/P1/P2 profile probes |
| `probe-matrix` | Concurrent topology-aware sweeps, schema-3 reports and JSONL checkpoints |
| `preflight` | Secrets, permissions and optional certificate guards |
| `fleet` | `plan`, `apply`, `status`, `rotate` and `drift` |
| `host` | Local TOML registry `list`, `show`, `add` and `remove` |
| `ai-docs` | `llms.txt`, `llms-full.txt` and per-document Markdown |
| `update` | Bounded advisory release check with a 24-hour cache |
| `completions` | Bash, Zsh, Fish and PowerShell; `pwsh` is an alias |

`deploy` stops for review after both `make plan` and `make dry-run`.
`reconverge` uses the same runtime review. `--yes` skips only the settings
confirmation. Use the Make targets for scripted runs.

Both commands refuse before their first step unless the private mappings that
the deploy controller reads are exported as paths of existing files:
`DEPLOY_SSH_CONTEXTS_FILE` always, and also `DEPLOY_PROMOTION_CONFIG_FILE` and
`DEPLOY_SSH_BASELINE_FAILURE_RECEIPTS_FILE` unless you run `reconverge --dry-run`.
[The deploy guide](../docs/how-to/deploy.md#re-deploy-after-a-config-or-secrets-edit)
describes each mapping. `vpnd` reads them from the environment only, so it
refuses a value that is set only in `.fleet.mk`. It checks presence; the
controller still validates owner, mode and content. The mappings come from an
enrolled node, so `deploy` cannot take a fresh node from provisioning to a
deployed state: provision and enroll that node with the Make targets in
[the quickstart](../docs/tutorials/quickstart.md) first.

```bash
vpnd deploy --explain
vpnd reconverge --env prod --dry-run
printf '%s\n' "$TOKEN" | vpnd share phone --qr --token-stdin
vpnd share phone --token-file ~/.config/vpn-provision/sub-token
vpnd doctor --ai --bundle doctor.tar.gz
vpnd probe --profile p0
vpnd preflight --skip-certs
vpnd fleet status
vpnd host list --json
vpnd ai-docs --out ./ai-docs/
vpnd update --explain
vpnd completions bash
```

`share` reads the token from stdin or a private file owned by the current user.
Keep bearer tokens out of argv. Each run locks the encrypted registry selected by
Make, decrypts a private copy and leaves existing runtime files intact. The page
uses the HTTPS origin recorded when the publisher issued the grant. If a writer
holds the registry lock, wait for it to finish and retry. Without `--qr`, the
page omits QR images and removes prior owned QR files from the bundle.

`doctor --host` and `probe --host` pass the registered address to host-specific checks. Fleet and local permission checks are global; configured target and path canaries are labeled separately. Use the command's `--help` for all flags.

`fleet status` uses the existing inventory selected by `FLEET_INVENTORY` and
pins from `FLEET_KNOWN_HOSTS`; `HOSTS` selects exact provider/environment pairs.
It reports passive observations and local watchdog results, not client-path
reachability. `fleet rotate` requires a versioned plan with an explicit survivor
pool and authenticated liveness configuration. Resume accepts only the unchanged
plan and durable completed boundaries; uncertain in-flight work requires
operator reconciliation. See [the fleet contract](../docs/reference/protocol-liveness.md#fleet-status-and-coordinated-rotation).

## Device operations

Keep a reusable fleet profile in a private JSON file with mode `0600`. Copy
`schema_version`, `inventory`, `known_hosts`, `journal_host`, `nodes`, `publishers`
and `probe` from the [device manifest](../docs/how-to/device-lifecycle.md).
Keep only `hosts`, `awg_host` and `format` in the `delivery` object. Use new
request and recipient paths in an owner-only directory with mode `0700`.

```bash
vpnd device issue phone --fleet "$fleet" --manifest "$request" --out "$recipient"
vpnd operation plan --manifest "$request"
```

The first command creates only the request. Inspect the plan and set `digest`
to its approval value before you proceed.

```bash
vpnd operation prepare --manifest "$request" --approve "$digest"
vpnd operation run --manifest "$request"
vpnd operation status --manifest "$request"
vpnd operation verify --manifest "$request"
```

After an interruption, inspect `status` and use `resume` with the same request.
Finish pending requests on the revision that prepared them before you upgrade.
Use `refresh` to update existing grants, `rotate` to replace published grants,
`replace` to change the device credentials as well, and `revoke` to remove access.
Give each change a new request. Use `share --qr --type app` for an app import
code or `share --qr --type uri` for a subscription URL code. Read the complete
generation under `current/` in the output
directory. Use a new directory if the previous version wrote flat files.

The encrypted journal holds pending work and up to 64 recent records. A
failed verification records a separate observation. It cannot reopen a
completed operation. Keep the private `.device-operations/` directory next to
the journal authority. Its private files identify used requests after old
records leave the journal. Back it up with the authority while writers are
stopped. Loss of the index removes this older replay history.

## Infrastructure review

Use `vpnd fleet plan --plan "$plan"` with a new file in a private directory.
Review the plan, then use `vpnd fleet apply --plan "$plan" --approve "$approval"`
with the same provider and environment. The approval includes both and the
plan digest. `node provision` stops after inventory creation. Enroll the host
before deployment. `node replace` uses the blue-green procedure and its device
migration review. `node retire` requires an interactive terminal.

## `--explain`

Global flags work before or after subcommands. Every command accepts
`--explain`, which prints the underlying calls or local-artifact plan without
executing commands, contacting hosts, prompting or changing registry/cache
state. Secret-file locations are redacted. Inventory-dependent limits remain
explicitly unresolved.

## Man pages

Release packaging generates pages for the root, commands and subcommands
from the same parser definition. The
installer places all pages in `PREFIX/share/man/man1` and checks them against
the installed parser before publication.

```bash
MANPATH="$HOME/.local/share/man" man vpnd
MANPATH="$HOME/.local/share/man" man vpnd-probe-matrix
```

## Working directory

Infrastructure commands discover `Makefile`, `ansible/` and `terraform/` above
the current directory, or accept `--root` / `VPN_DEPLOY_ROOT`. Completions and
`update --explain` do not require a checkout. An installed `ai-docs` command can
use packaged documentation when the selected checkout has no `docs/` directory.

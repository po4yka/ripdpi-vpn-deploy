# Contributing

Thank you for helping. This page covers the development setup, the pull
request flow and where the detailed rules live. The project rules that
every contributor and coding agent follows are in [AGENTS.md](AGENTS.md);
the documentation rules are in [docs/STYLE.md](docs/STYLE.md). Please read
[the code of conduct](CODE_OF_CONDUCT.md) and
[the security policy](.github/SECURITY.md) first.

## What to work on

- Open work lives in [docs/backlog.md](docs/backlog.md). A PR that finishes
  an item removes it and names the evidence that it is done.
- Behaviour is described by living specs in [docs/specs/](docs/specs/README.md).
  A PR that changes behaviour updates the matching spec in the same commit;
  a non-obvious trade-off gets a record in `docs/decisions/`.
- Pull requests in these directions are closed with a pointer to the
  rationale: a CDN as the filtered-path baseline
  ([decision 0001](docs/decisions/0001-cdn-not-filtered-path-baseline.md)),
  a web admin panel, calendar-based credential rotation, Docker or
  Kubernetes on the data plane (Ansible plus systemd own runtime state),
  auto-deploy from `main`
  ([architecture rationale](docs/explanation/architecture-rationale.md)).

## First-time setup

Operator scripts need Bash 4.3 or later as `bash` in `PATH`, and
`make check-prereqs` checks this. macOS includes Bash 3.2, so install a newer
Bash there. You can paste documented commands into Bash or zsh. In zsh, run
`setopt interactive_comments` first: by default, interactive zsh does not
ignore `#` comment lines.

The complete local-gate reference setup targets a disposable **Ubuntu
24.04 x86-64 developer VM**, matching the hosted runner OS. Start with
`mise`, Git and Make available and run from the repository root. System
packages follow the distribution-managed dependencies in
[`.github/workflows/ci.yml`](.github/workflows/ci.yml); the repository does
not pin their versions.

```bash
set -euo pipefail
sudo apt-get update
sudo apt-get install -y build-essential pkg-config ca-certificates curl unzip \
  coreutils util-linux jq openssl openssh-client openssh-server age restic \
  shellcheck bats ssss nginx-light cloud-init
mise trust
mise install
mise exec -- make install-hooks
```

[`mise.toml`](mise.toml) owns the runtime and standalone-tool pins.
`install-hooks` uses that Python to install the hash-pinned
[`requirements.txt`](requirements.txt) with `--require-hashes --no-deps`,
then installs the pre-commit and commit-message hooks. Python tooling does
not provide actionlint, shellcheck, Bats, SOPS, Xray, sing-box or Node.js. The
unit tests need `node` on `PATH`; CI uses the version of the hosted runner, so
the setup selects a major version itself. For the other tools, the next block
reads their pins from CI instead of maintaining a second list; run
both blocks in the same Bash session.

```bash
set -euo pipefail
read -r setup_actionlint setup_sops setup_singbox setup_xray setup_xray_sha \
  < <(mise exec -- python - <<'PY'
from pathlib import Path
import re, yaml
ci_text = Path('.github/workflows/ci.yml').read_text()
jobs = yaml.safe_load(ci_text)['jobs']
steps = [step for job in jobs.values() for step in job.get('steps', [])]
actionlint = next(step['env']['ACTIONLINT_VERSION'] for step in steps
                  if 'ACTIONLINT_VERSION' in step.get('env', {}))
singbox = next(job['env']['SING_BOX_CLIENT_VERSION'] for job in jobs.values()
               if 'SING_BOX_CLIENT_VERSION' in job.get('env', {}))
sops = re.search(r'/sops/releases/download/v([^/]+)/sops-', ci_text).group(1)
xray = yaml.safe_load(Path('.github/actions/install-xray/action.yml').read_text())
xray_env = xray['runs']['steps'][0]['env']
print(actionlint, sops, singbox, xray_env['XRAY_VERSION'],
      xray_env['XRAY_SHA256'])
PY
)
setup_gate_tools=("node@24" "aqua:rhysd/actionlint@$setup_actionlint"
  "aqua:getsops/sops@$setup_sops" "sing-box@$setup_singbox")
```

Install those tools and initialise the local inputs used before the first
gate:

```bash
set -euo pipefail
mise install "${setup_gate_tools[@]}"
setup_xray_dir=$(mktemp -d)
curl -fsSL --connect-timeout 10 --max-time 120 \
  "https://github.com/XTLS/Xray-core/releases/download/$setup_xray/Xray-linux-64.zip" \
  -o "$setup_xray_dir/xray.zip"
printf '%s  %s\n' "$setup_xray_sha" "$setup_xray_dir/xray.zip" | sha256sum -c -
unzip -q "$setup_xray_dir/xray.zip" -d "$setup_xray_dir"
install -d "$HOME/.local/bin"
install -m 0755 "$setup_xray_dir/xray" "$HOME/.local/bin/xray"
install -m 0644 "$setup_xray_dir/geoip.dat" "$setup_xray_dir/geosite.dat" "$HOME/.local/bin/"
rm -r "$setup_xray_dir"
export PATH="$HOME/.local/bin:$PATH"
export ANSIBLE_COLLECTIONS_PATH="$PWD/.ansible/collections"
mise exec "${setup_gate_tools[@]}" -- make ansible-collections
mise exec "${setup_gate_tools[@]}" -- make terraform-init
mise exec "${setup_gate_tools[@]}" -- make check-prereqs
```

Notes on that block:

- Xray's version and Linux archive checksum come from
  [the shared CI installer](.github/actions/install-xray/action.yml). On a
  macOS workstation install the matching `Xray-macos-arm64-v8a.zip` or
  `Xray-macos-64.zip` asset of the same release, verified against its
  `.dgst` file; the templates-render commit hook needs the binary on `PATH`.
- `make check` and CI use the same collection installer. After three failed
  attempts, a final Galaxy HTTP 5xx response permits a download from pinned
  upstream commits. The installer checks archive hashes before extraction and
  verifies the versions against `requirements.yml`. Local validation refreshes
  schemas before it runs `ansible-lint --offline` with the installed collections.
- `make terraform-init` downloads the provider plugins of every root without
  touching remote state. `make check` also runs it.
- Terraform-specific commit hooks also invoke `terraform-docs` and
  `tflint` (see [`.pre-commit-config.yaml`](.pre-commit-config.yaml)); their
  versions are not pinned here.
- `check-prereqs` compares tool and Python package versions with the pins in
  `mise.toml` and `requirements.txt`. For SOPS, age, jq and ssh it checks
  presence only. It is not the CI parity gate.

In a new shell, repeat the pin-reading block and activate the tools:

```bash
export PATH="$HOME/.local/bin:$PATH"
export ANSIBLE_COLLECTIONS_PATH="$PWD/.ansible/collections"
setup_tool_environment=$(mise env --shell bash "${setup_gate_tools[@]}")
eval "$setup_tool_environment"
unset setup_tool_environment
```

Bare `mise exec --` recomputes the configured tool selection and can drop
these additional pins, so run the gate as
`mise exec "${setup_gate_tools[@]}" -- make check` or in the activated
session. An ambient `python3` can miss Ansible or use a different
dependency set; do not install `requirements.in` as an alternative to the
hash-pinned lock.

For a complete reference gate on macOS use the Ubuntu VM. Native Mac
checks need equivalent host tools, Darwin Xray and sing-box builds at the
same pins, GNU `timeout` named `timeout` and a real `flock` on `PATH`. The
cloud-init target needs a native `cloud-init` or a running Docker engine
for the digest-pinned fallback image. Compiler-backed native gates run
through `build-gate`; local checks do not replace the hosted Linux, Molecule,
security-service or live acceptance lanes.

Make reads an existing ignored `.fleet.mk` even for local test targets. If
operator configuration prevents a local check from starting, reproduce it
in a clean checkout without `.fleet.mk` before attributing it to source.

## Pull request flow

1. Branch from `main`. Keep diffs focused; a bug fix does not carry
   surrounding cleanup.
2. Run the narrowest check that exercises the change. Before you hand off a
   change that spans layers or touches schemas, secrets handling, CI or shared
   scripts, also run the full gate once:

   ```bash
   mise exec "${setup_gate_tools[@]}" -- make check
   ```

   `make check` is the fail-closed union of `make validate` and
   `make ci-fast`, whose unit tests include the docs guards.
   `make -j 4 check` runs the independent checks in parallel. When changing a
   role, also run `make molecule-test ROLE=<name>` when Docker is available: a
   PR does not run the native and Molecule checks, the `main` run after the
   merge does.
   [The testing reference](docs/reference/testing.md) maps each area to its
   CI coverage and names the lanes that remain CI-only.
3. Fill in [the pull request template](.github/PULL_REQUEST_TEMPLATE.md):
   spec, backlog item, scope, the exact commands you ran and what they showed. A
   skipped or failing check is reported as such.
4. `.github/workflows/ci.yml` owns the required PR workflow. Its
   `required checks` aggregator requires every selected job to succeed and
   every unselected job to be planned as skipped.
   [Branch protection](docs/how-to/branch-protection.md) lists the required
   statuses. Every PR is rebase-merged, so each of its commits lands on
   `main` unchanged.

## Commit messages

Subjects follow [Conventional Commits](https://www.conventionalcommits.org/).
They are the change record of the project. `CHANGELOG.md` records the vpnd
releases up to 5.0.0; it gets no new entries and is never edited by hand.

| Prefix | When |
|---|---|
| `feat:` | New role, transport profile, provider, vpnd subcommand, AWG cohort or operator capability |
| `fix:` | Bug fix in a role, template, script or document |
| `docs:` | Documentation only |
| `test:` | Molecule scenarios, validators, smoke tests |
| `refactor:` / `perf:` | Restructure or performance change without behaviour change |
| `chore:` / `build:` / `ci:` | Tooling, dependencies (including Dependabot PRs), workflows |
| `revert:` | Reverts a prior commit |

`feat!:`, `fix!:` or a `BREAKING CHANGE:` trailer marks a breaking change.
Do not add `Co-Authored-By:` trailers; the commit-message hook rejects them.

## Adding a role, template or script

- **New Ansible role, Terraform provider, vpnd command or AmneziaWG cohort:**
  follow [the change recipes](docs/how-to/change-recipes.md).
- **New template:** reference only variables that exist in role defaults,
  group_vars or the secrets schema. `*.json.j2` renders are validated as
  JSON; nginx `*.conf.j2` templates under a role whose directory name
  contains `nginx` run through `nginx -t`. Refresh golden snapshots with
  `make snapshot-update` after an intentional change.
- **New script:** `bash -n` and `shellcheck -s bash -S warning` must pass;
  add `# shellcheck disable=SCXXXX  # reason` for justified exceptions.
  Do not add other comments: `scripts/check-comments.py` refuses them. Print
  the usage from the script, and add a Make target if it is operator-facing.

## Documentation

- The tree, status line, naming and templates are defined in
  [docs/STYLE.md](docs/STYLE.md); [docs/README.md](docs/README.md) must list
  every page. `make docs-check` runs the guards.
- `docs/reference/make-targets.md`, `docs/reference/vpnd-commands.md` and
  `docs/llms.txt` are generated: run `make docs-reference` after changing
  the Makefile help text, the vpnd command tree or any page.

## Pull request titles, commits and merges

Use a Conventional Commit PR title and a Conventional Commit subject on every
commit in the PR, such as `fix(vpnd): reject invalid input` or
`ci: improve repository checks`. Each must have a supported type, an optional
lowercase scope, an optional breaking-change marker, and a nonempty subject.
Do not end it with a period, and do not add `Co-authored-by` trailers. CI
validates the title on every edit and every commit subject in the PR range,
because GitHub permits rebase merging only: each commit lands on `main`
unchanged. Reword commits on your own branch
before merging. GitHub deletes merged head branches automatically.
The owner can bypass CI only through a PR; branch integrity requirements remain
in force. See [repository policy](docs/how-to/branch-protection.md).

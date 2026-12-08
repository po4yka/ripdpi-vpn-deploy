# vpn-deploy — agent instructions

Canonical instructions for every coding agent in this repository. The root `CLAUDE.md` imports this file. This file holds only what automated checks cannot catch; the checks named below enforce the rest.

## Conversation language

Respond in the language of the user's message unless the user explicitly requests another language. Keep repository artifacts in their established language.

## Project

Reproducible, layered IaC for a four-tier outbound connectivity stack (P0 VLESS+REALITY+Vision on TCP/443, P1 nginx+XHTTP, P2 Hysteria2 and AmneziaWG, P3 manual fallbacks) against active L7 fingerprinting and aggressive QoS. Nodes are disposable: when an IP burns, recreate it from git + secrets instead of repairing it in place.

Layer ownership is strict: Terraform owns VPS, provider firewall, SSH key, DNS and floating IP; cloud-init owns the admin user, SSH hardening, python3 and the marker file; Ansible owns all runtime state; SOPS + age own secrets at rest; `vpnd` is a convenience CLI in front of Make/Terraform/Ansible/SOPS, never a replacement. The Makefile is the canonical operator surface.

Run `env -u MAKEFILES -u MAKEFLAGS -u GNUMAKEFLAGS -u MFLAGS make workspace-status` once at session start, and again only after you switch worktree or branch. Use this prefix only on a direct `make` call; pytest, git, Python and `./taskctl` never need it. Give subagents its output instead of having them run it. For a selected task, use `python3 scripts/workspace-status.py --task <TASK-ID> --json`.

## Hard rules

- Keep operator credentials and VPN secrets out of Git, Terraform inputs/outputs, cloud-init `user_data`, Ansible output and screenshots. Provider credentials live in env vars only; Terraform state and saved plans can hold generated credentials, so treat them as sensitive. Do not load or print plaintext secret material (`.env`, decrypted SOPS output, state or saved plan JSON) into the session: transcripts and logs leave the operator machine. In `secrets/local/` you may read the catalog, runners, input mappings, inventories, encrypted SOPS documents, plans, receipts, logs, recipient artifacts and client configurations; never read private keys (`keys/`), recovery material, state backups or decrypted secrets, and never quote secret values in replies, commits, logs or task notes: name the field and location instead.
- Never bypass safety gates (`--no-verify`, `--no-gpg-sign`, skipping gitleaks, pre-commit or ansible-lint) unless the user explicitly asks. When a hook fails, fix the cause.
- One UUID, REALITY shortId and AmneziaWG peer key per device; never copy them between devices.
- CDN is not the filtered-path baseline (`docs/decisions/0001-cdn-not-filtered-path-baseline.md`). Pin every version; pre-releases go through staging only.
- Name cohorts, profiles and configurations by technical signature (packet shape, protocol parameters, thresholds, observed DPI behaviour), never by carrier, ISP, region or operator. Knowledge the repo needs lives in the repo, not in external knowledge stores.

## Decision boundaries

Repository-local, reversible work needs no confirmation: editing files, running tests, linters, formatters, Molecule, `make check`/`ci-fast`/`validate`, refreshing snapshots you have reviewed, and committing your own changes locally.

These actions require user authorization because they touch real infrastructure, credentials or shared history. An explicit deploy, recreation, cleanup or PR request can authorize its necessary steps without naming each command:

- Make targets or scripts that use cloud credentials, inventory, SSH or decrypted secrets, including `plan`, `apply`, `destroy`, `staging-destroy`, `dry-run`, `deploy*`, `verify`, `security-verify`, `smoke-test`, `fleet-*`, `rotate-*`, `rollback-*`, `promote-spare`, `blue-green`, `decrypt`, `bootstrap-secrets`, `issue-*`, `install-*` (except the local `install-hooks`), `backup-state`, `restore-state`, and the `observability-*` lifecycle verbs other than `render`/`validate`.
- Direct `terraform`, `ansible-playbook`, `sops --decrypt` or SSH against real providers or hosts.
- Pushing, force-pushing, opening or merging PRs, tagging, `git reset --hard`, deleting branches, or discarding changes you did not make.

Apply existing authorization within its resource, action, cost and time bounds; recheck the current account, target, IP, plan and private inputs at action time, and ask again when those bounds change. A reviewable plan is still required before mutation. A request to open a PR does not authorize merging it. Force-push, history rewrites, destructive reset and discarding others' work require authorization for that specific operation.

For deployment acceptance, use [the scoped completion checklist](docs/how-to/deploy.md#acceptance-scope-and-completion). Choose recreation for a disposable node with unavailable management access; use rescue/GRUB only when the owner explicitly chooses that emergency path.

## Build and verify

Targets are listed in [the generated Make reference](docs/reference/make-targets.md); `docs/reference/testing.md` maps each area to its CI coverage.

Verify in proportion to risk. Make all related edits first, then run the narrowest check that exercises them (the matching test file, `make molecule-test ROLE=<name>`, `make snapshot-check`, `make tf-test`, `make vpnd-test`, `make docs-check`). Run `make check` once before handing off changes that span layers or touch schemas, secrets handling, CI or shared scripts; CI runs every check the changed paths select. A passing check stays valid until its inputs change. After a failure, rerun only the failing check until it passes, then the gate once. Report the commands you ran and their results; a skipped or failing check is reported as such.

Toolchains are pinned in `mise.toml`; if a non-interactive shell resolves a different `python3`, run commands through `mise exec -- <cmd>`. An operator-local `.fleet.mk` feeds every `make` call, so confirm a Make-driven test failure against a clean checkout before treating it as a regression. Known local-only failures: real `sops` under an untrusted mise `HOME`, liveness profile tests when local sing-box or Xray differs from the CI pin, and tests that fail only under `-n auto`.

### Writing tests

Each test must protect a behavior or regression that existing tests do not catch. Extend the matching test or its parametrization instead of writing a near copy. Assert behavior you can observe by running the code; use a source assertion only for a contract that cannot run offline (Make and workflow wiring, security properties of Ansible, systemd, Terraform and templates, version pins). Take expected values from literals, fixtures or an independent method, never from the implementation. Fake only external boundaries, and do not add production parameters only to inject test wiring. When you delete or simplify a test, name the test that still catches the regression.

## Where knowledge lives

- `docs/README.md` lists every page; `docs/STYLE.md` sets the rules `tests/unit/test_docs_index.py` enforces. Generated references (`make docs-reference`) are never edited by hand.
- Before collecting or moving credentials, issuing or revoking access, changing operator configuration or preparing recovery, read [the local kit contract](docs/how-to/local-operator-kit.md). After an interruption or worktree change, follow [operator maintenance](docs/how-to/operator-maintenance.md) before reusing live inputs or retrying a transaction.
- Folder `CLAUDE.md` files hold each subtree's design decisions and pitfalls; detailed history is in the sibling `DESIGN-NOTES.md`. When a change makes a note false, update it in the same change. When the user says "remember", record it in the folder's `CLAUDE.md`.
- Skills live in `.agents/skills/<name>/SKILL.md`. Execution skills: `vpn-bootstrap` (fresh nodes), `vpn-deploy` (existing-node rollout), `vpn-acceptance` (evidence), `vpn-cleanup` (temporary-resource retirement); preparing a PR does not authorize their live recipes.
- Canonical sources for contracts, schemas, toggles and pins are listed in [the source-of-truth reference](docs/reference/source-of-truth.md).

## Tasks and specifications

Use the `repo-task-board` skill for portfolio task work; `docs/tasks/README.md` holds the policy. Only `./taskctl` performs lifecycle transitions and validation. OpenSpec is required for features, infrastructure behaviour, schemas, security/network changes, deployment lifecycle and cross-repository contracts.

## Code and commits

- Make the smallest complete change; reuse before writing new code; add no abstraction nobody asked for. Ponytail never removes security checks, secret handling or required gates.
- Tracked source carries no comments (`scripts/check-comments.py`); a non-obvious why goes in `docs/decisions/` or the folder `CLAUDE.md`, a known shortcut in a task.
- Conventional Commits; `CHANGELOG.md` is never edited by hand. No mention of AI assistants or their vendors in commit messages. Commit the task's own changes with explicit paths; keep diffs focused.
- Stage everything that belongs to the commit and confirm that `git diff --name-only` is empty before `git commit`: pre-commit moves unstaged changes into a patch file for the whole hook run, and a hook auto-fix conflict can lose that patch. On a cold hook cache, run `python3 -m pre_commit install-hooks` first; if `git ls-files -s` then lists foreign paths, `git read-tree HEAD` rebuilds the index. A gitleaks "go version does not match" failure means an inherited `GOROOT`: commit with `env -u GOROOT git commit`.

## Worktrees and pull requests

- Start each change in its own worktree from fresh `origin/main` (`git worktree add -b <branch> .worktrees/<slug> origin/main`). A new worktree has no ignored inputs: run `make task-tools` before `./taskctl openspec`, and take live inventory and input mappings from the local operator kit as [the deploy runbook](docs/how-to/deploy.md) describes.
- Open a pull request ready for review; use a draft only for a named merge condition, stated in the description's first line. After each push, confirm the head (`gh pr view <n> --json headRefOid`) and report `gh pr checks <n>`. Never call a pull request ready while a required check is pending or failed. The merge path is auto-merge (`gh pr merge <n> --auto --rebase`), enabled by the user or on request.
- `main` accepts rebase merges only; rebasing an open branch needs a force-push, so ask for it once and name the branch.
- When the user reports a merge, fetch `origin/main`, confirm `gh pr view <n> --json state`, report the merge commit's `ci` run, then remove the worktree and local branch you created (`git branch -D`).

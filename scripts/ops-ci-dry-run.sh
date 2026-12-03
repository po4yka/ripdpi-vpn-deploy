#!/usr/bin/env bash
# Dry-run one inventory host of the ops repository from a CI runner (W7 preview and merge runs).
# Usage: ops-ci-dry-run.sh <inventory alias>
# Expects the ops checkout at $GITHUB_WORKSPACE/ops, the public checkout at
# $GITHUB_WORKSPACE/public, the pinned venv at $RUNNER_TEMP/venv, a Tailnet join as
# tag:ci-deploy, and SOPS_AGE_KEY and CI_SSH_PRIVATE_KEY in the environment.
# Only the play recap, the changed and failed task names and the controller refusal reach the step summary.
set -euo pipefail
target="${1:?usage: ops-ci-dry-run.sh <inventory alias>}"
cd "$GITHUB_WORKSPACE"
umask 077
python="$RUNNER_TEMP/venv/bin/python"
work="$RUNNER_TEMP/dry-run"
mkdir -m 700 "$work" "$work/inputs"
plain="$work/plaintext.yaml"
trap 'make -C public --no-print-directory clean SECRETS_FILE="$plain" > /dev/null 2>&1 || true; rm -rf "$work"' EXIT
printf '%s\n' "$CI_SSH_PRIVATE_KEY" > "$work/ci-ssh-key"
# The inventory names the operator key path; the runner uses its own private copy of the CI key.
sed "s|^ansible_ssh_private_key_file=.*|ansible_ssh_private_key_file=$work/ci-ssh-key|" \
  ops/config/inventories/current.ini > "$work/inventory.ini"
"$python" public/scripts/ops_deploy_inputs.py --root ops --out "$work/inputs" "$target" > /dev/null
read -r provider environment cohorts < <(PYTHONPATH=public/scripts "$python" - "$work/inventory.ini" "$target" <<'PY'
import sys, fleet_inspection
host = fleet_inspection.select_hosts(sys.argv[1], [sys.argv[2]], read_key=False, include_variables=True,
                                     include_cohorts=True)[0]
print(host["variables"]["provider"], host["variables"]["env"], ",".join(host["cohorts"]) or "-")
PY
)
[ "$cohorts" = "-" ] && cohorts=""
printf 'include %s/ops/fleet.mk\n' "$GITHUB_WORKSPACE" > public/.fleet.mk
export PATH="$RUNNER_TEMP/venv/bin:$PATH" ANSIBLE_HOST_KEY_CHECKING=true DEPLOY_CI_TAILNET_HANDOFF='' \
  ANSIBLE_EXTRA_VARS_FILE="$work/inputs/extra-vars.yml" DEPLOY_SSH_CONTEXTS_FILE="$work/inputs/ssh-contexts.json"
set -- ANSIBLE_LIMIT="$target" ANSIBLE_TAGS='' ANSIBLE_INVENTORY="$work/inventory.ini" ENV="$environment" \
  PROVIDER="$provider" COHORTS="$cohorts" \
  SECRETS_FILE="$plain" INSPECT_KNOWN_HOSTS="$GITHUB_WORKSPACE/ops/config/known_hosts"
make -C public --no-print-directory decrypt "$@" > "$work/decrypt.log" 2>&1 \
  || { echo "decrypt failed"; exit 1; }
status=0
make -C public --no-print-directory dry-run "$@" > "$work/dry-run.log" 2>&1 || status=$?
# Only the recap, the changed and failed task names and the controller's refusal line
# ("deploy: <fixed message>", never a value) leave the runner.
"$python" - "$work/dry-run.log" "$target" "$status" <<'PY' >> "$GITHUB_STEP_SUMMARY"
import re, sys
log, target, status = open(sys.argv[1], errors="replace").read().splitlines(), sys.argv[2], sys.argv[3]
task, changed, failed, recap, refusals = None, [], [], [], []
for line in log:
    if m := re.match(r"TASK \[([^\]]{1,200})\]", line):
        task = m.group(1)
    elif line.startswith("changed: ") and task and task not in changed:
        changed.append(task)
    elif line.startswith(("fatal: ", "failed: ")) and task and task not in failed:
        failed.append(task)
    elif re.match(rf"{re.escape(target)}\s+: ok=", line):
        recap.append(re.sub(r"\s+", " ", line))
    elif re.fullmatch(r"deploy: [A-Za-z0-9 ,:()./_-]{1,160}", line) and line not in refusals:
        refusals.append(line)
print(f"### Dry-run {target} (exit {status})")
print(*(f"- recap: {line}" for line in recap), sep="\n")
print(*(f"- changed: {name}" for name in changed), sep="\n")
print(*(f"- failed: {name}" for name in failed), sep="\n")
print(*(f"- refused: {line}" for line in refusals), sep="\n")
PY
exit "$status"

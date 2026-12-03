#!/usr/bin/env bash
# Dry-run, or dry-run and deploy, one inventory host of the ops repository from a CI runner (W7).
# Usage: ops-ci-host.sh dry-run|deploy <inventory alias>
# Expects the ops checkout at $GITHUB_WORKSPACE/ops, the public checkout at
# $GITHUB_WORKSPACE/public, the pinned venv at $RUNNER_TEMP/venv, a Tailnet join as
# tag:ci-deploy, and SOPS_AGE_KEY and CI_SSH_PRIVATE_KEY in the environment. A deploy also needs
# OpenTofu on PATH and the read-only state identity in TF_VAR_state_passphrase,
# AWS_ACCESS_KEY_ID and AWS_SECRET_ACCESS_KEY: it runs only after its own dry-run passed, binds
# the promotion proof to the current state through scripts/ops_deploy_promotion.py, then runs
# make deploy and make verify. Only play recaps, changed and failed task names and the
# controller's refusal line reach the step summary.
set -euo pipefail
mode="${1:?usage: ops-ci-host.sh dry-run|deploy <inventory alias>}"
target="${2:?usage: ops-ci-host.sh dry-run|deploy <inventory alias>}"
case "$mode" in dry-run | deploy) ;; *) echo "usage: ops-ci-host.sh dry-run|deploy <inventory alias>" >&2; exit 2 ;; esac
cd "$GITHUB_WORKSPACE"
umask 077
python="$RUNNER_TEMP/venv/bin/python"
work="$RUNNER_TEMP/ops-host"
mkdir -m 700 "$work" "$work/inputs"
plain="$work/plaintext.yaml"
# The deploy installs a sentinel SSH config that names the CI key; it goes with the key.
trap 'make -C public --no-print-directory clean SECRETS_FILE="$plain" > /dev/null 2>&1 || true; rm -rf "$work"
  if [ "$mode" = deploy ]; then rm -f "$HOME/.ssh/config"; fi' EXIT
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

# Only the recap, the changed and failed task names and the controller's refusal line
# ("deploy: <fixed message>", never a value) leave the runner.
summarize() {
  "$python" - "$1" "$target" "$2" "$3" <<'PY' >> "$GITHUB_STEP_SUMMARY"
import re, sys
log, target, goal, status = open(sys.argv[1], errors="replace").read().splitlines(), *sys.argv[2:]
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
print(f"### {goal} {target} (exit {status})")
for label, values in (("recap", recap), ("changed", changed), ("failed", failed), ("refused", refusals)):
    for value in values:
        print(f"- {label}: {value}")
PY
}

make -C public --no-print-directory decrypt "$@" > "$work/decrypt.log" 2>&1 \
  || { echo "decrypt failed"; exit 1; }
status=0
make -C public --no-print-directory dry-run "$@" > "$work/dry-run.log" 2>&1 || status=$?
summarize "$work/dry-run.log" Dry-run "$status"
if [ "$mode" = dry-run ] || [ "$status" -ne 0 ]; then
  exit "$status"
fi

# Deploy: the promotion proof needs the pinned probe engines, the state digests of target and
# sentinel, and SSH to the sentinel with the CI key and the pinned host keys.
"$python" public/scripts/install-liveness-engines.py "$work/bin"
export PATH="$work/bin:$PATH" TF_BACKEND_ROOT="$GITHUB_WORKSPACE/ops/config/backend"
printf '%s\n' "$SOPS_AGE_KEY" > "$work/age.key"
# The promotion preflight reads its inputs only as private mode-0600 files; a checkout writes 0644.
install -m 600 "ops/config/$environment.secrets.sops.yaml" "$work/secrets.sops.yaml"
mkdir -m 700 "$work/promotion"
template="ops/config/deploy/$target/promotion.json"
for row in target sentinel; do
  read -r row_provider row_environment < <("$python" -c \
    'import json,sys; r=json.load(open(sys.argv[1]))["provisioning"][sys.argv[2]]; print(r["provider"], r["environment"])' \
    "$template" "$row")
  make -C public --no-print-directory PROVIDER="$row_provider" ENV="$row_environment" init > "$work/init.log" 2>&1 \
    || { echo "state backend init failed for the $row"; exit 1; }
done
digest="$(cd public && scripts/deploy-source-identity.sh --digest)"
revision="$(git -C public rev-parse HEAD)"
written="$(PYTHONPATH=public/scripts "$python" public/scripts/ops_deploy_promotion.py --root ops --out "$work/promotion" \
  --secrets "$plain" --sops-file "$work/secrets.sops.yaml" \
  --age-key-file "$work/age.key" --identity "$work/ci-ssh-key" --known-hosts "$GITHUB_WORKSPACE/ops/config/known_hosts" \
  --inventory "$work/inventory.ini" --digest "$digest" --revision "$revision" "$target")"
read -r promotion_file sinks_file ssh_config < <(printf '%s' "$written" | "$python" -c \
  'import json,sys; w=json.load(sys.stdin); print(w["DEPLOY_PROMOTION_CONFIG_FILE"], w["DEPLOY_SSH_BASELINE_FAILURE_RECEIPTS_FILE"], w["SENTINEL_SSH_CONFIG"])')
[ -d "$HOME/.ssh" ] || mkdir -m 700 "$HOME/.ssh"
install -m 600 "$ssh_config" "$HOME/.ssh/config"
export DEPLOY_PROMOTION_CONFIG_FILE="$promotion_file" DEPLOY_SSH_BASELINE_FAILURE_RECEIPTS_FILE="$sinks_file"
make -C public --no-print-directory deploy "$@" > "$work/deploy.log" 2>&1 || status=$?
summarize "$work/deploy.log" Deploy "$status"
# The SSH promotion's failure receipt holds one fixed reason from FAILURE_REASONS and goes with the work
# directory, so the summary keeps that category for reconciliation.
"$python" - "$work/promotion/baseline-failure.json" <<'PY' >> "$GITHUB_STEP_SUMMARY"
import json, re, sys
try:
    reason = json.load(open(sys.argv[1])).get("reason", "")
except (OSError, ValueError, AttributeError):
    sys.exit(0)
if isinstance(reason, str) and re.fullmatch(r"[a-z][a-z-]{0,79}", reason):
    print(f"- SSH promotion failure receipt: {reason}")
PY
[ "$status" -eq 0 ] || exit "$status"
make -C public --no-print-directory verify "$@" > "$work/verify.log" 2>&1 || status=$?
summarize "$work/verify.log" Verify "$status"
exit "$status"

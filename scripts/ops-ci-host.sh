#!/usr/bin/env bash
set -euo pipefail
mode="${1:?usage: ops-ci-host.sh dry-run|verify|deploy <inventory alias>}"
target="${2:?usage: ops-ci-host.sh dry-run|verify|deploy <inventory alias>}"
case "$mode" in dry-run | verify | deploy) ;; *) echo "usage: ops-ci-host.sh dry-run|verify|deploy <inventory alias>" >&2; exit 2 ;; esac
cd "$GITHUB_WORKSPACE"
umask 077
python="$RUNNER_TEMP/venv/bin/python"
work="$RUNNER_TEMP/ops-host"
mkdir -m 700 "$work" "$work/inputs"
plain="$work/plaintext.yaml"
trap 'make -C public --no-print-directory clean SECRETS_FILE="$plain" > /dev/null 2>&1 || true; rm -rf "$work"
  if [ "$mode" = deploy ]; then rm -f "$HOME/.ssh/config"; fi' EXIT
printf '%s\n' "$CI_SSH_PRIVATE_KEY" > "$work/ci-ssh-key"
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
unset DEPLOY_REVIEW_FILE DEPLOY_REVIEW_SHA256 DEPLOY_RECOVERY_APPROVAL
preview() {
  local status=0
  make -C public --no-print-directory dry-run "$@" > "$work/dry-run.log" 2>&1 || status=$?
  summarize "$work/dry-run.log" Dry-run "$status"
  return "$status"
}
if [ "$mode" = dry-run ]; then
  preview "$@"
  exit 0
fi

"$python" public/scripts/install-liveness-engines.py "$work/bin"
export PATH="$work/bin:$PATH" TF_BACKEND_ROOT="$GITHUB_WORKSPACE/ops/config/backend"
node_ssh() {
  ANSIBLE_SSH_ARGS="$(PYTHONPATH=public/scripts "$python" - "$work/inventory.ini" "$target" "$GITHUB_WORKSPACE/ops/config/known_hosts" <<'PY'
import importlib.util, sys, fleet_inspection
spec = importlib.util.spec_from_file_location("deploy_controller", "public/scripts/deploy-controller.py")
controller = importlib.util.module_from_spec(spec)
spec.loader.exec_module(controller)
host = fleet_inspection.select_hosts(sys.argv[1], [sys.argv[2]])[0]
print(controller.portable_ssh_arguments(fleet_inspection.ssh_command(host, sys.argv[3])))
PY
)"
  export ANSIBLE_SSH_ARGS ANSIBLE_SSH_COMMON_ARGS='' ANSIBLE_SSH_EXTRA_ARGS=''
}
check() {
  local status=0
  make -C public --no-print-directory "$1" "${@:3}" > "$work/$1.log" 2>&1 || status=$?
  summarize "$work/$1.log" "$2" "$status"
  return "$status"
}
if [ "$mode" = verify ]; then
  node_ssh
  status=0
  VPN_SCHEDULED_VERIFY=1 check verify Verify "$@" || status=$?
  check security-verify Acceptance "$@" || status=$?
  exit "$status"
fi
printf '%s\n' "$SOPS_AGE_KEY" > "$work/age.key"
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
preview "$@" DEPLOY_REVIEW_FILE="$work/runtime.approval"
IFS= read -r review < "$work/runtime.approval"
[[ "$review" =~ ^[0-9a-f]{64}$ ]] || exit 1
status=0
make -C public --no-print-directory deploy "$@" DEPLOY_REVIEW_SHA256="$review" > "$work/deploy.log" 2>&1 || status=$?
summarize "$work/deploy.log" Deploy "$status"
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
node_ssh
check verify Verify "$@"

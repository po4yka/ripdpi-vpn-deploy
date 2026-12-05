#!/usr/bin/env bash
set -euo pipefail
usage='usage: ops-ci-tofu.sh plan <provider>/<environment> [<encrypted plan>] | apply <provider>/<environment> <encrypted plan> <sha256>'
mode="${1:-}"
target="${2:-}"
case "$mode" in plan) [ $# -le 3 ] ;; apply) [ $# -eq 4 ] && [[ "$4" =~ ^[0-9a-f]{64}$ ]] ;; *) false ;; esac \
  && [[ "$target" =~ ^[a-z0-9-]+/[A-Za-z0-9][A-Za-z0-9-]*$ ]] || { echo "$usage" >&2; exit 2; }
provider="${target%%/*}"
environment="${target#*/}"
cd "$GITHUB_WORKSPACE"
umask 077
work="$RUNNER_TEMP/ops-tofu"
mkdir -m 700 "$work"
trap 'rm -rf "$work"' EXIT
plan="$work/plan.tfplan"
printf 'include %s/ops/fleet.mk\n' "$GITHUB_WORKSPACE" > public/.fleet.mk
export PATH="$RUNNER_TEMP/venv/bin:$PATH" TF_BACKEND_ROOT="$GITHUB_WORKSPACE/ops/config/backend"
tofu_make() {
  make -C public --no-print-directory PROVIDER="$provider" ENV="$environment" "$@"
}
summarize() {
  (cd public && PROVIDER="$provider" ENV="$environment" scripts/terraform-env.sh show -json "$plan") | python3 -c '
import collections, json, sys
plan = json.load(sys.stdin)
counts = collections.Counter("/".join(change["change"]["actions"]) for change in plan.get("resource_changes", []))
print("\n".join([f"### {sys.argv[1]}"] + [f"- {action}: {count}" for action, count in sorted(counts.items())]))' \
    "$1" >> "$GITHUB_STEP_SUMMARY"
}

tofu_make init > "$work/init.log" 2>&1 || { grep -E '^(Error|│ Error)' "$work/init.log" | head -n 20 >&2; exit 1; }
if [ "$mode" = plan ]; then
  tofu_make plan TF_PLAN_FILE="$plan" > "$work/plan.log" 2>&1 \
    || { grep -E 'Error|policy check' "$work/plan.log" | head -n 20 >&2; exit 1; }
  summarize "Plan $target"
  grep -E 'Terraform policy check' "$work/plan.log" >> "$GITHUB_STEP_SUMMARY" || true
  if [ $# -eq 3 ]; then
    age -r "$PLAN_AGE_RECIPIENT" -o "$3" "$plan"
    sha256sum "$plan" | cut -d ' ' -f 1
  fi
  exit 0
fi

printf '%s\n' "$PLAN_AGE_KEY" > "$work/age.key"
unset PLAN_AGE_KEY
age -d -i "$work/age.key" -o "$plan" "$3" \
  || { echo "the saved plan does not decrypt with this environment's key"; exit 1; }
[ "$(sha256sum "$plan" | cut -d ' ' -f 1)" = "$4" ] \
  || { echo "the saved plan differs from the approved one; merge a new request after its preview"; exit 1; }
summarize "Apply $target"
status=0
tofu_make apply TF_PLAN_FILE="$plan" > "$work/apply.log" 2>&1 || status=$?
grep -E '^Apply complete!|Terraform policy check' "$work/apply.log" >> "$GITHUB_STEP_SUMMARY" || true
[ "$status" -eq 0 ] || grep -E '^(Error|│ Error)' "$work/apply.log" | head -n 20
exit "$status"

#!/usr/bin/env bash
set -euo pipefail
usage='usage: ops-ci-tofu.sh drift <provider>/<environment> | plan|destroy-plan <provider>/<environment> [<encrypted plan>] | apply|destroy <provider>/<environment> <encrypted plan> <sha256>'
mode="${1:-}"
target="${2:-}"
case "$mode" in drift) [ $# -eq 2 ] ;; plan|destroy-plan) [ $# -le 3 ] ;; apply|destroy) [ $# -eq 4 ] && [[ "$4" =~ ^[0-9a-f]{64}$ ]] ;; *) false ;; esac \
  && [[ "$target" =~ ^[a-z0-9-]+/[A-Za-z0-9][A-Za-z0-9-]*$ ]] || { echo "$usage" >&2; exit 2; }
provider="${target%%/*}"
environment="${target#*/}"
cd "$GITHUB_WORKSPACE"
umask 077
work="$RUNNER_TEMP/ops-tofu"
mkdir -m 700 "$work"
trap 'rm -rf "$work"' EXIT
plan="$work/plan.tfplan"
case "$mode" in
  drift) kind=drift ;;
  plan|apply) kind=plan ;;
  destroy-plan|destroy) kind=destroy-plan ;;
esac
printf 'tofu-v2 %s %s\n' "$kind" "$target" > "$work/context"
export PATH="$RUNNER_TEMP/venv/bin:$PATH" TF_BACKEND_ROOT="$GITHUB_WORKSPACE/ops/config/backend"
tofu_make() {
  env -u TF_PLAN_FILE -u TF_PLAN_APPROVAL -u TF_PLAN_APPROVAL_FILE \
    make -C public --no-print-directory PROVIDER="$provider" ENV="$environment" "$@"
}
summarize() {
  (cd public && PROVIDER="$provider" ENV="$environment" scripts/terraform-env.sh show -json "$plan") | python3 -c '
import collections, json, os, sys
plan = json.load(sys.stdin)
changes = [(change.get("address", ""), change["change"]) for change in plan.get("resource_changes", [])]
counts = collections.Counter("/".join(change["actions"]) for _address, change in changes)
print("\n".join([f"### {sys.argv[1]}"] + [f"- {action}: {count}" for action, count in sorted(counts.items())]))
try:
    with open(os.environ["GITHUB_EVENT_PATH"], encoding="utf-8") as event:
        private = json.load(event)["repository"]["private"] is True
except (KeyError, OSError, TypeError, ValueError):
    private = False
def code(text):
    tick = chr(96)
    return tick + "".join(char if char.isprintable() and char != tick else "?" for char in text) + tick
rows = [(address, change) for address, change in changes if set(change["actions"]) - {"no-op", "read"}]
if rows and not private:
    print("\nResource names are listed only in a private repository.")
elif rows:
    print()
    for address, change in sorted(rows, key=lambda row: (not {"delete", "forget"} & set(row[1]["actions"]), row[0])):
        forced = sorted({".".join(map(str, path)) for path in change.get("replace_paths") or []})
        reason = " (forced by " + ", ".join(map(code, forced)) + ")" if forced else ""
        print("- " + "/".join(change["actions"]) + " " + code(address) + reason)' \
    "$1" >> "$GITHUB_STEP_SUMMARY"
}

if [ "$mode" = apply ] || [ "$mode" = destroy ]; then
  printf '%s\n' "$PLAN_AGE_KEY" > "$work/age.key"
  unset PLAN_AGE_KEY
  age -d -i "$work/age.key" -o "$work/bound" "$3" \
    || { echo "the saved plan does not decrypt with this environment's key"; exit 1; }
  [ "$(sha256sum "$work/bound" | cut -d ' ' -f 1)" = "$4" ] \
    || { echo "the saved plan differs from the approved one; merge a new request after its preview"; exit 1; }
  head -n 1 "$work/bound" | cmp -s - "$work/context" \
    || { echo "saved plan context mismatch; request a new preview" >&2; exit 1; }
  tail -n +2 "$work/bound" > "$plan"
  test -s "$plan"
fi
printf 'include %s/ops/fleet.mk\n' "$GITHUB_WORKSPACE" > public/.fleet.mk
tofu_make init > "$work/init.log" 2>&1 || { grep -E '^(Error|│ Error)' "$work/init.log" | head -n 20 >&2; exit 1; }
if [ "$mode" != apply ] && [ "$mode" != destroy ]; then
  if [ "$mode" != destroy-plan ]; then
    tofu_make plan TF_PLAN_FILE="$plan" TF_PLAN_APPROVAL_FILE="$work/checked" > "$work/plan.log" 2>&1 \
      || { grep -E 'Error|policy check|control plane' "$work/plan.log" | head -n 20 >&2; exit 1; }
  else
    tofu_make destroy DESTROY_ARGS="--save-plan $plan" > "$work/plan.log" 2>&1 \
      || { grep -E '^(Error|│ Error)|refusing|does not delete expected resource' "$work/plan.log" | head -n 20 >&2; exit 1; }
  fi
  digest="$(sha256sum "$plan" | cut -d ' ' -f 1)"
  if [ "$mode" != destroy-plan ] && [ "$(< "$work/checked")" != "$target:$digest" ]; then
    echo "the saved plan differs from the policy review" >&2
    exit 1
  fi
  summarize "${mode^} $target"
  grep -E 'Terraform policy check' "$work/plan.log" >> "$GITHUB_STEP_SUMMARY" || true
  if [ "$mode" = drift ]; then
    changes="$( (cd public && PROVIDER="$provider" ENV="$environment" scripts/terraform-env.sh show -json "$plan") | python3 -c '
import json, sys
print(sum(1 for change in json.load(sys.stdin).get("resource_changes", [])
          if set(change["change"]["actions"]) - {"no-op", "read"}))')"
    [ "$changes" = 0 ] || { echo "drift in $target: $changes resource changes" | tee -a "$GITHUB_STEP_SUMMARY" >&2; exit 1; }
    exit 0
  fi
  if [ $# -eq 3 ]; then
    cat "$work/context" "$plan" > "$work/bound"
    [ "$(tail -n +2 "$work/bound" | sha256sum | cut -d ' ' -f 1)" = "$digest" ] \
      || { echo "saved plan changed after review" >&2; exit 1; }
    age -r "$PLAN_AGE_RECIPIENT" -o "$3" "$work/bound"
    sha256sum "$work/bound" | cut -d ' ' -f 1
  fi
  exit 0
fi

digest="$(sha256sum "$plan" | cut -d ' ' -f 1)"
summarize "${mode^} $target"
status=0
if [ "$mode" = apply ]; then
  tofu_make apply TF_PLAN_FILE="$plan" TF_PLAN_APPROVAL="$target:$digest" > "$work/apply.log" 2>&1 || status=$?
else
  tofu_make destroy DESTROY_ARGS="--apply-saved-plan $plan" > "$work/apply.log" 2>&1 || status=$?
fi
grep -E '^(Apply|Destroy) complete!|Terraform policy check' "$work/apply.log" >> "$GITHUB_STEP_SUMMARY" || true
[ "$status" -eq 0 ] || grep -E '^(Error|│ Error)' "$work/apply.log" | head -n 20
exit "$status"

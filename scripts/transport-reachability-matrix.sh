#!/usr/bin/env bash
set -euo pipefail
PROFILE=""
SECRETS=""
OUTPUT_DIR=""
while [[ $# -gt 0 ]]; do
  case "$1" in
    --profile) PROFILE="$2"; shift 2 ;;
    --secrets) SECRETS="$2"; shift 2 ;;
    --output-dir) OUTPUT_DIR="$2"; shift 2 ;;
    *) echo "unknown argument: $1" >&2; exit 2 ;;
  esac
done
case "$PROFILE" in p0|p0p1|p0p1p2|p0p4|p0p5) ;; *)
  echo 'one supported --profile is required' >&2; exit 2 ;;
esac
[[ -f "$SECRETS" && -n "$OUTPUT_DIR" ]] || {
  echo 'usage: transport-reachability-matrix.sh --profile PROFILE --secrets FILE --output-dir NEW-DIR' >&2
  exit 2
}
: "${PROVIDER:?PROVIDER required}"
: "${ENV:?ENV required}"
: "${TAILNET_HANDOFFS:?TAILNET_HANDOFFS required}"
REPO_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
mkdir -p "$(dirname "$OUTPUT_DIR")"
mkdir "$OUTPUT_DIR"
HOST_ALIAS="$(PROVIDER="$PROVIDER" ENV="$ENV" "$REPO_ROOT/scripts/terraform-env.sh" output -raw server_hostname)"
[[ "$HOST_ALIAS" =~ ^[A-Za-z0-9][A-Za-z0-9_.-]*$ ]] || exit 1
EXIT_IP="$(PROVIDER="$PROVIDER" ENV="$ENV" "$REPO_ROOT/scripts/terraform-env.sh" output -raw service_ipv4)"
python3 - "$EXIT_IP" <<'PYIP'
import ipaddress, sys
ipaddress.IPv4Address(sys.argv[1])
PYIP
HOSTS="${PROVIDER}:${ENV}" COHORTS="ci-${PROFILE}" \
  "$REPO_ROOT/scripts/render-inventory.sh"
unset DEPLOY_REVIEW_FILE DEPLOY_REVIEW_SHA256 DEPLOY_RECOVERY_APPROVAL
review_dir="$(mktemp -d)"
trap 'rm -rf -- "$review_dir"' EXIT
review_dir="$(cd "$review_dir" && pwd -P)"
inputs=("SECRETS_FILE=$SECRETS" "ANSIBLE_LIMIT=$HOST_ALIAS")
make -C "$REPO_ROOT" dry-run "${inputs[@]}" DEPLOY_REVIEW_FILE="$review_dir/runtime"
IFS= read -r review < "$review_dir/runtime"
[[ "$review" =~ ^[0-9a-f]{64}$ ]] || exit 1
make -C "$REPO_ROOT" deploy "${inputs[@]}" DEPLOY_REVIEW_SHA256="$review"
make -C "$REPO_ROOT" verify smoke-test "${inputs[@]}"

"$REPO_ROOT/scripts/probe-sni-survival.sh" "$EXIT_IP" \
  --secrets "$SECRETS" --vantage "${VANTAGE:-unfiltered}" \
  --out "$OUTPUT_DIR/sni-survival.json"
"$REPO_ROOT/scripts/run-rkn-block-checker.sh" "$EXIT_IP" \
  --state-dir "$OUTPUT_DIR/runner-baseline"
python3 - "$OUTPUT_DIR" "$PROFILE" "$EXIT_IP" <<'PYREPORT'
import json
from pathlib import Path
import sys
root, profile, address = Path(sys.argv[1]), sys.argv[2], sys.argv[3]
reports = {
    'sni_survival': root / 'sni-survival.json',
    'runner_direct_baseline': root / 'runner-baseline' / address / 'latest.json',
}
for path in reports.values():
    value = json.loads(path.read_text())
    if not isinstance(value, dict) or not value:
        sys.exit('probe report is empty or malformed')
index = {
    'schema_version': 2, 'profile': profile, 'cohort': 'ci-' + profile,
    'exit_ip': address, 'server_verify_and_smoke': 'passed',
    'transport_client_acceptance': 'not_measured',
    'reports': {name: str(path.relative_to(root)) for name, path in reports.items()},
}
(root / 'index.json').write_text(json.dumps(index, indent=2) + '\n')
PYREPORT

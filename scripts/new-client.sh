#!/usr/bin/env bash
set -euo pipefail
emit_uri=0
if [[ "${1:-}" == "--emit-uri" ]]; then
  emit_uri=1
  shift
fi
[[ $# == 1 ]] || { echo 'usage: new-client.sh [--emit-uri] <name>' >&2; exit 2; }
repo_root="$(cd "$(dirname "$0")/.." && pwd)"
deploy_env="${ENV:-prod}"
provider="${PROVIDER:-upcloud}"
sops_file="${SOPS_FILE:-${HOME}/.config/vpn-provision/${deploy_env}.secrets.sops.yaml}"
uri_args=()
if [[ -n "${XRAY_COHORTS:-}" ]]; then
  [[ "$XRAY_COHORTS" =~ ^[a-zA-Z0-9_-]+(,[a-zA-Z0-9_-]+)*$ ]] || { echo 'invalid XRAY_COHORTS' >&2; exit 2; }
  IFS=, read -ra cohorts <<< "$XRAY_COHORTS"
  for cohort in "${cohorts[@]}"; do
    uri_args+=("--xray-cohort=$cohort")
  done
fi
if [[ "$emit_uri" == 1 ]]; then
  [[ -n "${OUTPUT:-}" ]] || { echo "OUTPUT=<new private recipient file> required with --emit-uri" >&2; exit 2; }
  uri_args+=(--emit-uri --output "$OUTPUT" --endpoint "${SERVER_IPV4:?SERVER_IPV4 required}" --cohort "${COHORT:?COHORT required}")
fi
python3 "${repo_root}/scripts/awg_client_cli.py" enroll --host "${provider}:${deploy_env}" \
  --file "$sops_file" --all-profiles "${uri_args[@]}" -- "$1"
ENV="$deploy_env" PROVIDER="$provider" "${repo_root}/scripts/audit-log.sh" append-best-effort \
  --action new-client --client "$1" --note "emit_uri=${emit_uri}" >&2

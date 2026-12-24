#!/usr/bin/env bash
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
STATE_DIR="${HOME}/.cache/vpn-deploy"
mkdir -p "$STATE_DIR"

PROVIDER="${PROVIDER:-upcloud}"
ENV="${ENV:-prod}"
STATE_FILE="${STATE_DIR}/asn-${PROVIDER}-${ENV}.state"
if [[ -n "${IP:-}" ]]; then
  python3 - "$IP" <<'PY'
import ipaddress, sys
ipaddress.IPv4Address(sys.argv[1])
PY
  STATE_FILE="${STATE_DIR}/asn-${PROVIDER}-${ENV}-${IP}.state"
fi

if [[ -z "${IP:-}" ]]; then
  IP="$(PROVIDER="$PROVIDER" ENV="$ENV" "${REPO_ROOT}/scripts/terraform-env.sh" output -raw service_ipv4 2>/dev/null || true)"
fi
if [[ -z "${IP:-}" ]]; then
  echo "no IP available (tofu output missing? export IP=… to override)" >&2
  exit 2
fi

new_line="$("${REPO_ROOT}/scripts/probe-asn.sh" "$IP")"
new_asn="$(printf '%s' "$new_line" | awk -F'\t' '{print $2}')"
new_org="$(printf '%s' "$new_line" | awk -F'\t' '{print $5}')"

old_asn=""
if [[ -f "$STATE_FILE" ]]; then
  old_asn="$(awk -F'\t' '{print $2}' "$STATE_FILE")"
fi

AVOID_ASNS_LIST="$("${REPO_ROOT}/scripts/hoster-avoid-asns.py")"
read -r -a AVOID_ASNS <<<"$AVOID_ASNS_LIST"

in_avoid_tier() {
  local asn="$1"
  local bad
  for bad in "${AVOID_ASNS[@]}"; do
    [[ "$asn" == "$bad" ]] && return 0
  done
  return 1
}

send_alert() {
  local msg="$1"
  local title="$2"
  echo "$msg"
  if [[ -n "${NTFY_URL:-}${NTFY_TOPIC:-}" ]]; then
    "${REPO_ROOT}/scripts/ntfy-curl-config.sh" | curl -fsS --connect-timeout 5 --max-time 15 -X POST \
      --config - \
      -H "Title: ${title}" \
      -H "Priority: high" \
      -H "Tags: warning,vpn,asn-drift" \
      --data-raw "$msg" >/dev/null || true
  fi
}

if [[ -z "$old_asn" ]]; then
  echo "first run: recording AS${new_asn} (${new_org})"
  if in_avoid_tier "$new_asn"; then
    echo "WARNING: AS${new_asn} is in the Avoid tier — review docs/reference/provider-notes.md" >&2
  fi
elif [[ "$old_asn" != "$new_asn" ]]; then
  msg="ASN drift on ${PROVIDER}:${ENV} IP=${IP}
old=AS${old_asn} → new=AS${new_asn} (${new_org})
Review docs/reference/provider-notes.md tier table and rotate if Avoid."
  send_alert "$msg" "ASN drift ${PROVIDER}:${ENV}"
elif in_avoid_tier "$new_asn"; then
  msg="ASN Avoid-tier on ${PROVIDER}:${ENV} IP=${IP}
AS${new_asn} (${new_org}) is in the Avoid tier (no number change).
Review docs/reference/provider-notes.md tier table and rotate."
  send_alert "$msg" "ASN Avoid-tier ${PROVIDER}:${ENV}"
else
  echo "no drift: AS${new_asn} (${new_org})"
fi

printf '%s\n' "$new_line" > "$STATE_FILE"
chmod 0600 "$STATE_FILE"

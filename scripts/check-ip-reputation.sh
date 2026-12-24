#!/usr/bin/env bash
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
CACHE_DIR="${HOME}/.cache/vpn-deploy"
mkdir -p "$CACHE_DIR"

PROVIDER="${PROVIDER:-upcloud}"
ENV="${ENV:-prod}"

if [[ -z "${IP:-}" ]]; then
  IP="$(PROVIDER="$PROVIDER" ENV="$ENV" "${REPO_ROOT}/scripts/terraform-env.sh" output -raw service_ipv4 2>/dev/null || true)"
fi
if [[ -z "${IP:-}" ]]; then
  echo "no IP available (tofu output missing? export IP=… to override)" >&2
  exit 2
fi
if [[ ! "$IP" =~ ^([0-9]{1,3}\.){3}[0-9]{1,3}$ ]] \
   || ! python3 -c 'import ipaddress, sys; ipaddress.IPv4Address(sys.argv[1])' "$IP" 2>/dev/null; then
  echo "IP must be a dotted IPv4 address" >&2
  exit 2
fi

IFS=. read -r a b c d <<< "$IP"
rev="${d}.${c}.${b}.${a}"

findings=()
unmeasured=0

spamhaus_q="${rev}.zen.spamhaus.org"
if ! spam_resp="$(python3 "${REPO_ROOT}/scripts/doh-lookup.py" A "$spamhaus_q" | head -1)"; then
  echo "reputation check did not run: the encrypted lookup failed" >&2
  exit 2
fi
if [[ -n "$spam_resp" ]]; then
  if [[ "$spam_resp" =~ ^127\.255\.255\. ]]; then
    echo "Spamhaus zen was not measured: it refuses this resolver (${spam_resp});" \
         "set DOH_URL to a resolver of your own" >&2
    unmeasured=1
  else
    findings+=("Spamhaus zen: listed (response=$spam_resp)")
  fi
fi

fh_cache="${FIREHOL_NETSET_FILE:-${CACHE_DIR}/firehol_level1.netset}"
if [[ ! -f "$fh_cache" ]]; then
  echo "  (info) FireHOL netset not present; set FIREHOL_NETSET_FILE to enable that check" >&2
fi
if [[ -f "$fh_cache" ]] && python3 - "$IP" "$fh_cache" <<'PY'
import ipaddress, pathlib, sys
ip = ipaddress.ip_address(sys.argv[1])
for line in pathlib.Path(sys.argv[2]).read_text().splitlines():
    line = line.strip()
    if not line or line.startswith('#'): continue
    if ip in ipaddress.ip_network(line, strict=False):
        sys.exit(0)
sys.exit(1)
PY
then
  findings+=("FireHOL Level 1: listed in $fh_cache")
fi

if [[ -n "${ABUSEIPDB_KEY:-}" ]]; then
  score="$(ABUSEIPDB_KEY="${ABUSEIPDB_KEY}" IP="${IP}" python3 - <<'PY' 2>/dev/null || true
import json
import os
import urllib.parse
import urllib.request

query = urllib.parse.urlencode({"ipAddress": os.environ["IP"], "maxAgeInDays": "30"})
request = urllib.request.Request(
    f"https://api.abuseipdb.com/api/v2/check?{query}",
    headers={"Key": os.environ["ABUSEIPDB_KEY"], "Accept": "application/json"},
)
with urllib.request.urlopen(request, timeout=10) as response:
    print(json.load(response)["data"]["abuseConfidenceScore"])
PY
  )"
  if [[ "${score:-0}" =~ ^[0-9]+$ ]] && (( score >= 25 )); then
    findings+=("AbuseIPDB: abuseConfidenceScore=${score}")
  fi
fi

echo "IP=${IP}  provider=${PROVIDER}  env=${ENV}"
if (( ${#findings[@]} == 0 )); then
  if (( unmeasured )); then
    echo "INCOMPLETE — no finding, but a block list was not measured" >&2
    exit 2
  fi
  echo "OK — IP reputation clean"
  exit 0
fi

printf '  - %s\n' "${findings[@]}"

if [[ -n "${NTFY_URL:-}${NTFY_TOPIC:-}" ]]; then
  msg="IP reputation finding on ${PROVIDER}:${ENV} IP=${IP}
$(printf '%s\n' "${findings[@]}")"
  "${REPO_ROOT}/scripts/ntfy-curl-config.sh" | curl -fsS --connect-timeout 5 --max-time 15 -X POST \
    --config - \
    -H "Title: IP reputation: ${PROVIDER}:${ENV}" \
    -H "Priority: high" \
    -H "Tags: warning,vpn,ip-reputation" \
    --data-raw "$msg" >/dev/null || true
fi
exit 1

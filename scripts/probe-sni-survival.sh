#!/usr/bin/env bash
set -euo pipefail

EXIT_IP="${1:-}"
[[ -n "$EXIT_IP" && "$EXIT_IP" != --* ]] || {
  echo "usage: $0 <exit-ip> [--server-names <list>] [--secrets <path>] [--out <path>] [--port <n>] [--timeout <s>] [--vantage <label>]" >&2
  exit 2
}
shift

SERVER_NAMES="${SERVER_NAMES:-}"
SECRETS=""
OUT=""
PORT=443
TIMEOUT=8
VANTAGE="${VANTAGE:-unfiltered}"

while [[ $# -gt 0 ]]; do
  case "$1" in
    --server-names) SERVER_NAMES="$2"; shift 2 ;;
    --secrets)      SECRETS="$2"; shift 2 ;;
    --out)          OUT="$2"; shift 2 ;;
    --port)         PORT="$2"; shift 2 ;;
    --timeout)      TIMEOUT="$2"; shift 2 ;;
    --vantage)      VANTAGE="$2"; shift 2 ;;
    *) echo "unknown arg: $1" >&2; exit 2 ;;
  esac
done

command -v openssl >/dev/null 2>&1 || { echo "missing: openssl" >&2; exit 1; }
command -v python3 >/dev/null 2>&1 || { echo "missing: python3" >&2; exit 1; }

if command -v timeout >/dev/null 2>&1; then
  TIMEOUT_BIN="timeout"
elif command -v gtimeout >/dev/null 2>&1; then
  TIMEOUT_BIN="gtimeout"
else
  echo "missing: timeout (install coreutils; macOS provides 'gtimeout')" >&2
  exit 1
fi

if [[ -z "$SERVER_NAMES" ]]; then
  if [[ -n "$SECRETS" && -f "$SECRETS" ]]; then
    SERVER_NAMES="$(python3 - "$SECRETS" <<'PY'
import re
import sys
import yaml

try:
    with open(sys.argv[1], encoding="utf-8") as source:
        names = yaml.safe_load(source)["xray"]["server_names"]
    if not isinstance(names, list) or not names or any(
        not isinstance(name, str)
        or re.fullmatch(r"[A-Za-z0-9.-]{1,253}", name) is None
        for name in names
    ):
        raise ValueError
except (OSError, UnicodeError, yaml.YAMLError, TypeError, KeyError, ValueError):
    sys.exit("invalid xray.server_names in secrets")
print(" ".join(names))
PY
)"
  fi
fi

[[ -n "$SERVER_NAMES" ]] || { echo "no server_names: pass --server-names, set SERVER_NAMES, or give --secrets with xray.server_names" >&2; exit 1; }

echo "SNI-variant survival probe → ${EXIT_IP}:${PORT}  (vantage: ${VANTAGE})"
if [[ "$VANTAGE" == "unfiltered" ]]; then
  echo "NOTE: vantage=unfiltered — results are a reachability baseline, NOT a filtered-path survival verdict." >&2
fi

sni_variants() {
  local n="${1#www.}"
  printf '%s\n%s\n' "$n" "www.$n"
}

classify_sni() {
  local sni="$1" out
  out="$("$TIMEOUT_BIN" "$TIMEOUT" openssl s_client \
          -connect "${EXIT_IP}:${PORT}" -servername "$sni" \
          -tls1_3 -alpn h2 </dev/null 2>&1 || true)"
  if printf '%s' "$out" | grep -q -- '-----BEGIN CERTIFICATE-----'; then
    echo "survived"
  elif printf '%s' "$out" | grep -q '^CONNECTED'; then
    echo "blocked"
  else
    echo "error"
  fi
}

TSV="$(mktemp -t sni-survival.XXXXXX)"
trap 'rm -f "$TSV"' EXIT

for sn in $SERVER_NAMES; do
  sn_clean="${sn//,/}"
  [[ -z "$sn_clean" ]] && continue
  while IFS= read -r variant; do
    [[ -z "$variant" ]] && continue
    verdict="$(classify_sni "$variant")"
    printf '%s\t%s\t%s\n' "$sn_clean" "$variant" "$verdict" >> "$TSV"
    echo "  ${sn_clean}: ${variant} → ${verdict}"
  done < <(sni_variants "$sn_clean" | sort -u)
done

REPORT="$(EXIT_IP="$EXIT_IP" PORT="$PORT" VANTAGE="$VANTAGE" python3 - "$TSV" <<'PY'
import json, os, sys, datetime

tsv = sys.argv[1]
rows = []
with open(tsv, encoding="utf-8") as fh:
    for line in fh:
        parts = line.rstrip("\n").split("\t")
        if len(parts) == 3:
            rows.append(parts)

by_name = {}
order = []
for sname, sni, verdict in rows:
    if sname not in by_name:
        by_name[sname] = {}
        order.append(sname)
    by_name[sname][sni] = verdict

results = []
for sname in order:
    variants = by_name[sname]
    survived = sorted(s for s, v in variants.items() if v == "survived")
    results.append({
        "server_name": sname,
        "variants": variants,
        "survived": survived,
    })

report = {
    "schema_version": 1,
    "vantage": os.environ["VANTAGE"],
    "exit_ip": os.environ["EXIT_IP"],
    "port": int(os.environ["PORT"]),
    "captured_at": datetime.datetime.now(datetime.timezone.utc)
        .replace(microsecond=0).isoformat(),
    "results": results,
}
print(json.dumps(report, indent=2))
PY
)"

if [[ -n "$OUT" ]]; then
  printf '%s\n' "$REPORT" > "$OUT"
  echo "wrote $OUT"
else
  printf '%s\n' "$REPORT"
fi

if [[ "$VANTAGE" != "unfiltered" ]]; then
  echo
  echo "Pick the SURVIVED variant for xray.server_names. If both survive, prefer"
  echo "the one already covered by the target certificate SAN (validate-reality-target.sh)."
  echo "If bare and www. disagree, that disagreement is the whole point — do not"
  echo "assume the 'canonical' form; use what survived from this vantage."
fi

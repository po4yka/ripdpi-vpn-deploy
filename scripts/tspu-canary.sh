#!/usr/bin/env bash
set -euo pipefail

run_timeout() {
  local secs="$1"; shift
  if command -v timeout >/dev/null 2>&1; then
    timeout "$secs" "$@"
  elif command -v gtimeout >/dev/null 2>&1; then
    gtimeout "$secs" "$@"
  else
    "$@"
  fi
}

STATE_DIR="${HOME}/.cache/vpn-deploy/tspu-canary"
mkdir -p "$STATE_DIR"

: "${CANARY_TLS_HOST:=www.example.com}"
: "${CANARY_TLS_PORT:=443}"
: "${CANARY_WG_HOST:=}"
: "${CANARY_DTLS_HOST:=}"
: "${CANARY_VLESS_HOST:=}"
: "${CANARY_BASELINE_HOST:=www.cloudflare.com}"

today_file="${STATE_DIR}/$(date -u +%Y-%m-%d).tsv"
yest_file="${STATE_DIR}/$(date -u -d 'yesterday' +%Y-%m-%d 2>/dev/null || date -u -v-1d +%Y-%m-%d).tsv"
results=()

probe() {
  local name="$1" verdict="$2"
  results+=("$(printf '%s\t%s' "$name" "$verdict")")
  printf '  %-15s %s\n' "$name" "$verdict"
}

run_tls() {
  local host="$1" port="$2"
  if run_timeout 8 openssl s_client -connect "${host}:${port}" -servername "${host}" \
        -tls1_3 -alpn h2 </dev/null 2>/dev/null \
        | grep "BEGIN CERTIFICATE" >/dev/null; then
    echo pass
  else
    echo fail
  fi
}

run_dtls() {
  local host="$1" port="$2"
  if run_timeout 8 openssl s_client -connect "${host}:${port}" -dtls1_2 \
        </dev/null 2>/dev/null \
        | grep "BEGIN CERTIFICATE" >/dev/null; then
    echo pass
  else
    echo fail
  fi
}

run_baseline() {
  if curl -fsS --connect-timeout 5 --max-time 8 -o /dev/null "https://${CANARY_BASELINE_HOST}/cdn-cgi/trace"; then
    echo pass
  else
    echo fail
  fi
}

run_wg() {
  local hostport="$1"
  python3 - <<PY
import socket, sys
host, _, port = "$hostport".partition(":")
if not host or not port:
    sys.exit("skip")
try:
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.settimeout(3)
    s.sendto(b"\\x01\\x00\\x00\\x00" + b"\\x00" * 144, (host, int(port)))
    s.recv(2048)
    print("pass")
except socket.timeout:
    print("fail")
except Exception:
    print("fail")
PY
}

echo "DPI canary run $(date -u +%Y-%m-%dT%H:%M:%SZ)"
echo "  endpoints: tls=${CANARY_TLS_HOST}:${CANARY_TLS_PORT}"
echo "             wg=${CANARY_WG_HOST:-(unset; skipped)}"
echo "             dtls=${CANARY_DTLS_HOST:-(unset; skipped)}"
echo "             vless=${CANARY_VLESS_HOST:-(unset; skipped)}"
echo "             baseline=${CANARY_BASELINE_HOST}"
echo

probe "plain-https"  "$(run_baseline)"
probe "tls-no-utls"  "$(run_tls "$CANARY_TLS_HOST" "$CANARY_TLS_PORT")"
if [[ -n "$CANARY_DTLS_HOST" ]]; then
  probe "dtls12" "$(run_dtls "${CANARY_DTLS_HOST%%:*}" "${CANARY_DTLS_HOST##*:}")"
else
  probe "dtls12" "skip"
fi
if [[ -n "$CANARY_WG_HOST" ]]; then
  probe "wg-handshake" "$(run_wg "$CANARY_WG_HOST")"
else
  probe "wg-handshake" "skip"
fi
if [[ -n "$CANARY_VLESS_HOST" ]]; then
  probe "classic-vless" "$(run_tls "${CANARY_VLESS_HOST%%:*}" "${CANARY_VLESS_HOST##*:}")"
else
  probe "classic-vless" "skip"
fi

printf '%s\n' "${results[@]}" > "$today_file"
chmod 0600 "$today_file"

echo
echo "stored: $today_file"

if [[ -f "$yest_file" ]]; then
  diff_out="$(diff -u "$yest_file" "$today_file" || true)"
  if [[ -n "$diff_out" ]]; then
    echo
    echo "DRIFT — verdicts changed since yesterday:"
    echo "$diff_out"
    if [[ -n "${NTFY_URL:-}${NTFY_TOPIC:-}" ]]; then
      "$(dirname "$0")/ntfy-curl-config.sh" | curl -fsS --connect-timeout 5 --max-time 15 -X POST \
        --config - \
        -H "Title: DPI canary drift" \
        -H "Priority: high" \
        -H "Tags: warning,tspu,canary" \
        --data-raw "$diff_out" >/dev/null || true
    fi
  else
    echo
    echo "no drift since yesterday"
  fi
else
  echo
  echo "no yesterday baseline yet (file: $yest_file)"
fi

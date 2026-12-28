#!/usr/bin/env bash
set -euo pipefail

PROVIDER="${PROVIDER:-upcloud}"
ENV="${ENV:-prod}"
REPO_ROOT="$(cd "$(dirname "$0")/.." && pwd)"

IP="$(PROVIDER="$PROVIDER" ENV="$ENV" "${REPO_ROOT}/scripts/terraform-env.sh" output -raw service_ipv4)"

echo "== TCP/443 handshake to ${IP} =="
if openssl s_client -connect "${IP}:443" -servername "${SNI_TARGET:-www.cloudflare.com}" -tls1_3 < /dev/null 2>/dev/null \
   | grep -E "Verify return code|Cipher" ; then
  echo "OK"
else
  echo "FAIL: TLS handshake to ${IP}:443"
  exit 1
fi

if [[ "${ENABLE_HYSTERIA:-1}" == "1" ]]; then
  echo "== UDP/443 best-effort probe to ${IP} =="
  if echo | nc -u -w 1 -z "${IP}" 443 2>&1 | grep "succeeded" >/dev/null; then
    echo "OK"
  else
    echo "(unverified — nc -u is best-effort; test with the real client.)"
  fi
fi

if [[ -n "${HTTP_HOST:-}" ]]; then
  HTTP_PORT="${HTTP_PORT:-443}"
  echo "== HTTPS HEAD https://${HTTP_HOST}:${HTTP_PORT}/ =="
  if curl -fsS --head --connect-timeout 5 --resolve "${HTTP_HOST}:${HTTP_PORT}:${IP}" "https://${HTTP_HOST}:${HTTP_PORT}/" >/dev/null; then
    echo "OK"
  else
    echo "FAIL: public site root did not return 200"
    exit 1
  fi
fi

echo "all probes passed"

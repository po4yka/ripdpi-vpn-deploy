#!/usr/bin/env bash
set -euo pipefail

if [[ -n "${NTFY_URL:-}" && -z "${NTFY_TOPIC:-}" ]]; then
  credentials="$(python3 "$(dirname "$0")/opslib/ntfy_credentials.py")" || credentials=""
  NTFY_TOPIC="${credentials%%$'\n'*}"
  NTFY_TOKEN=""
  [[ "$credentials" != *$'\n'* ]] || NTFY_TOKEN="${credentials#*$'\n'}"
fi

if [[ -z "${NTFY_URL:-}" || -z "${NTFY_TOPIC:-}" ]]; then
  echo "ntfy-curl-config: no alert was sent; set NTFY_URL to your notification service, and NTFY_TOPIC or watchdog_secrets.ntfy_topic in SOPS_FILE to its topic" >&2
  exit 1
fi

for value in "$NTFY_URL" "$NTFY_TOPIC" "${NTFY_TOKEN:-}"; do
  if [[ "$value" == *$'\n'* || "$value" == *$'\r'* ]]; then
    echo "ntfy-curl-config: a notification value contains a line break" >&2
    exit 1
  fi
done

quoted() {
  local value="$1"
  value="${value//\\/\\\\}"
  printf '%s' "${value//\"/\\\"}"
}

printf 'url = "%s"\n' "$(quoted "${NTFY_URL%/}/${NTFY_TOPIC}")"
if [[ -n "${NTFY_TOKEN:-}" ]]; then
  printf 'header = "Authorization: Bearer %s"\n' "$(quoted "$NTFY_TOKEN")"
fi

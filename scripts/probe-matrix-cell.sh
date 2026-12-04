#!/usr/bin/env bash
set -euo pipefail

: "${PROTOCOL:?missing PROTOCOL}"
: "${MATRIX_CONFIG:?missing MATRIX_CONFIG}"
: "${TARGET_ID:?missing TARGET_ID}"
: "${CONTROL_VERDICT:?missing CONTROL_VERDICT}"

case "$PROTOCOL" in
  mtproto|xhttp-vless|xhttp-trojan|tcp-trojan|tls-non-443) ;;
  *) echo '{"verdict":"error","rtt_ms":null,"error_kind":"protocol-unknown"}'; exit 0 ;;
esac

exec python3 "$(dirname "$0")/probe-matrix-driver.py" cell \
  --config "$MATRIX_CONFIG" \
  --target-id "$TARGET_ID" \
  --protocol "$PROTOCOL" \
  --control-verdict "$CONTROL_VERDICT"

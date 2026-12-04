#!/usr/bin/env bash
set -euo pipefail

PROVIDER="${PROVIDER:-upcloud}"
ENV="${ENV:-prod}"
REPO_ROOT="$(cd "$(dirname "$0")/.." && pwd)"

ip="${IP:-}"
if [[ -z "$ip" ]]; then
  ip="$(PROVIDER="$PROVIDER" ENV="$ENV" "${REPO_ROOT}/scripts/terraform-env.sh" output -raw server_ipv4 2>/dev/null || true)"
fi
admin="$(PROVIDER="$PROVIDER" ENV="$ENV" "${REPO_ROOT}/scripts/terraform-env.sh" output -raw admin_user 2>/dev/null || echo admin)"
if ! [[ "$ip" =~ ^[0-9]+\.[0-9]+\.[0-9]+\.[0-9]+$ ]]; then
  echo "no IP available for ${PROVIDER}:${ENV}" >&2
  exit 2
fi

today="$(date -u +%Y-%m-%d)"
host_suffix=""
[[ -z "${IP:-}" ]] || host_suffix="-explicit-host"
umask 077
report_dir="${XDG_STATE_HOME:-${HOME}/.local/state}/vpn-provision/reports"
mkdir -p "$report_dir"
local_out="${report_dir}/probing-${PROVIDER}-${ENV}${host_suffix}-${today}.md"
: > "$local_out"
chmod 0600 "$local_out"

ssh_opts=(-o BatchMode=yes -o ConnectTimeout=10 -o StrictHostKeyChecking=accept-new)

ssh "${ssh_opts[@]}" "${admin}@${ip}" "sudo python3 - >/dev/null" \
  < "${REPO_ROOT}/scripts/probing-summary-remote.py"
ssh "${ssh_opts[@]}" "${admin}@${ip}" \
  "sudo cat /var/log/vpn-probing-summary-${today}.md" \
  > "$local_out"

echo "wrote $local_out"
echo
head -20 "$local_out"

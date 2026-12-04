#!/usr/bin/env bash
# Install the operator-side cron jobs documented in each watcher's
# header. Generates a single `vpn-deploy` cron block and writes it
# after reading the current user's existing entries. For drift and verified kit backup jobs on Linux
# and macOS, use make operator-schedule (cron and launchd respectively).
#
# Idempotent: every entry is keyed under a single # vpn-deploy marker
# block, so re-runs replace the block rather than appending duplicates.
#
# Usage:
#   PROVIDER=upcloud ENV=prod scripts/install-operator-crons.sh
#   scripts/install-operator-crons.sh --dry-run        # render without reading crontab
#   scripts/install-operator-crons.sh --preview        # compare with installed jobs
#   scripts/install-operator-crons.sh --allow-removals # install a reviewed smaller block
#   scripts/install-operator-crons.sh --remove         # uninstall
#
# What gets installed:
#   */30 *  burn-check                catches IP-burn within 30 min
#   daily   asn-drift                 alerts on ASN reassignment
#   daily   check-ip-reputation       Spamhaus / optional FireHOL file / AbuseIPDB
#   */2 *   watch-spare               (only when warm-spare ENV set)
#                                      uses protocol quorum when LIVENESS_CONFIG is set
#   */2 *   monitor-protocol-liveness (when LIVENESS_CONFIG is set without
#                                      a warm-spare ENV)
#   daily   tspu-canary               DPI rule-drift probes
#   daily   probing-summary           7-day rollup
#   daily   backup-state              age snapshot of the remote state
#                                      (only when STATE_IDENTITY_SOPS_FILE and
#                                      STATE_PASSPHRASE_SOPS_FILE are set; both
#                                      reach the job through sops exec-env)
#   daily   probe-payload-throttle    per-ASN ~16 KiB payload-throttle probe
#                                      (only when PAYLOAD_THROTTLE_HOST is set)
#   daily   monitor-reality-target    active target ASN/path signal
#                                      (only when REALITY_TARGET_VANTAGE is set)
#   daily   renew-self-steal-cert     reissue the P0 self-steal pair when due
#                                      (only when SELF_STEAL_SOPS_FILE and
#                                      SELF_STEAL_DNS_ENV_FILE are set; the latter
#                                      holds only VULTR_API_KEY for sops exec-env)
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
PROVIDER="${PROVIDER:-upcloud}"
ENV="${ENV:-prod}"
WARM_SPARE_ENV="${WARM_SPARE_ENV:-}"
PAYLOAD_THROTTLE_HOST="${PAYLOAD_THROTTLE_HOST:-}"
REALITY_TARGET_VANTAGE="${REALITY_TARGET_VANTAGE:-}"
SELF_STEAL_SOPS_FILE="${SELF_STEAL_SOPS_FILE:-}"
SELF_STEAL_DNS_ENV_FILE="${SELF_STEAL_DNS_ENV_FILE:-}"
STATE_IDENTITY_SOPS_FILE="${STATE_IDENTITY_SOPS_FILE:-}"
STATE_PASSPHRASE_SOPS_FILE="${STATE_PASSPHRASE_SOPS_FILE:-}"
LIVENESS_CONFIG="${LIVENESS_CONFIG:-}"
SOPS_FILE="${SOPS_FILE:-}"
SOPS_AGE_KEY_FILE="${SOPS_AGE_KEY_FILE:-}"
OPERATOR_PATH="${OPERATOR_PATH:-}"
# Optional: the notification service for scheduled alerts, and the DNS-over-HTTPS
# resolver for the reputation and ASN checks. Neither has a public default here.
NTFY_URL="${NTFY_URL:-}"
DOH_URL="${DOH_URL:-}"

DRY_RUN=0
PREVIEW=0
ALLOW_REMOVALS=0
REMOVE=0
while [[ $# -gt 0 ]]; do
  case "$1" in
    --dry-run) DRY_RUN=1; shift ;;
    --preview) PREVIEW=1; shift ;;
    --allow-removals) ALLOW_REMOVALS=1; shift ;;
    --remove)  REMOVE=1;  shift ;;
    -h|--help) sed -n '2,/^set -euo/p' "$0" | sed '$d' >&2; exit 1 ;;
    *) echo "unknown arg: $1" >&2; exit 1 ;;
  esac
done

if [[ -n "$REALITY_TARGET_VANTAGE" ]]; then
  if [[ "$REALITY_TARGET_VANTAGE" == "unfiltered" ]] || ! [[ "$REALITY_TARGET_VANTAGE" =~ ^[A-Za-z0-9._-]+$ ]]; then
    echo "REALITY_TARGET_VANTAGE must be a filtered technical label using letters, digits, dot, underscore, or hyphen" >&2
    exit 2
  fi
fi
# cron cuts a line at %, and the job line runs in a shell.
for name in PROVIDER ENV WARM_SPARE_ENV; do
  [[ -z "${!name}" || "${!name}" =~ ^[A-Za-z0-9._-]+$ ]] || {
    echo "${name} must use only letters, digits, dot, underscore, or hyphen" >&2
    exit 2
  }
done
[[ -z "$PAYLOAD_THROTTLE_HOST" || "$PAYLOAD_THROTTLE_HOST" =~ ^[A-Za-z0-9._:-]+$ ]] || {
  echo "PAYLOAD_THROTTLE_HOST must be a host name or IP address" >&2
  exit 2
}

MARKER_BEGIN="# vpn-deploy: BEGIN — managed block, do not edit"
MARKER_END="# vpn-deploy: END"

build_operator_path() {
  local command_name command_path directory result="" separator=""
  if [[ -n "$OPERATOR_PATH" ]]; then
    printf '%s' "$OPERATOR_PATH"
    return
  fi
  # Order is significant: the validated operator Python must precede Apple's
  # dependency-minimal /usr/bin/python3 in cron's lookup path.
  for command_name in python3 sops age lego tofu ansible-playbook jq make curl ssh logger openssl git gtimeout timeout whois dig host; do
    command_path="$(command -v "$command_name" 2>/dev/null || true)"
    [[ "$command_path" == /* ]] || continue
    directory="${command_path%/*}"
    case ":${result}:" in
      *":${directory}:"*) continue ;;
    esac
    result+="${separator}${directory}"
    separator=":"
  done
  for directory in /usr/local/bin /usr/bin /bin /usr/sbin /sbin; do
    case ":${result}:" in
      *":${directory}:"*) continue ;;
    esac
    result+="${separator}${directory}"
    separator=":"
  done
  printf '%s' "$result"
}

payload_throttle_log_dir() {
  printf '%s' "${XDG_STATE_HOME:-${HOME}/.local/state}/vpn-provision/logs"
}

ensure_log_dir() {
  # Chmod only the leaf directory we own; a custom XDG_STATE_HOME keeps the
  # permissions its owner chose.
  local dir
  dir="$(payload_throttle_log_dir)"
  mkdir -p "$dir"
  chmod 0700 "$dir"
}

state_monitor_job() {
  local schedule="$1" goal="$2" tag="$3"
  printf "%s cd %s && %s PROVIDER=%q ENV=%q ./scripts/cron-log.sh %s make %s\n" \
    "$schedule" "$repo_q" "$monitor_env" "$PROVIDER" "$ENV" "$tag" "$goal"
}

make_block() {
  local repo="$1" repo_q provider_q env_q warm_spare_q payload_host_q vantage_q liveness_q sops_q age_key_q operator_path path_escaped
  printf -v repo_q '%q' "$repo"
  printf -v provider_q '%q' "$PROVIDER"
  printf -v env_q '%q' "$ENV"
  printf -v warm_spare_q '%q' "$WARM_SPARE_ENV"
  printf -v payload_host_q '%q' "$PAYLOAD_THROTTLE_HOST"
  printf -v vantage_q '%q' "$REALITY_TARGET_VANTAGE"
  printf -v sops_q '%q' "$SOPS_FILE"
  printf -v age_key_q '%q' "$SOPS_AGE_KEY_FILE"
  operator_path="$(build_operator_path)"
  [[ -n "$operator_path" && "$operator_path" != *$'\n'* && "$operator_path" != *$'\r'* ]] || {
    echo "OPERATOR_PATH must be one line" >&2
    return 1
  }
  (( ${#operator_path} <= 900 )) || {
    echo "OPERATOR_PATH exceeds the portable crontab line limit" >&2
    return 1
  }
  path_escaped="${operator_path//\\/\\\\}"
  path_escaped="${path_escaped//\"/\\\"}"
  local name value service_env=""
  for name in NTFY_URL DOH_URL; do
    value="${!name}"
    [[ -n "$value" ]] || continue
    [[ "$value" =~ ^https://[A-Za-z0-9._:/-]+$ ]] || {
      echo "${name} must be an https URL of letters, digits, dot, underscore, colon, slash or hyphen" >&2
      return 1
    }
    service_env+="${name}=\"${value}\""$'\n'
  done
  if [[ -z "$NTFY_URL" && ( -n "$LIVENESS_CONFIG" || -n "$REALITY_TARGET_VANTAGE" ) ]]; then
    echo "NTFY_URL is not set: the scheduled monitors record alerts but cannot deliver them" >&2
  fi
  cat <<EOF
${MARKER_BEGIN}
# Operator-side cron jobs for ${PROVIDER}:${ENV}.
# Refresh with make install-operator-crons or uninstall with make remove-operator-crons.
PATH="${path_escaped}"
${service_env}
27 3 * * *     cd ${repo_q} && ./scripts/cron-log.sh vpn-canary make tspu-canary
EOF
  local monitor_env=""
  if [[ -n "${MONITOR_STATE_IDENTITY_SOPS_FILE:-}" ]]; then
    for value in "$MONITOR_STATE_IDENTITY_SOPS_FILE" "$STATE_PASSPHRASE_SOPS_FILE"; do
      [[ "$value" == /* && "$value" != *%* && -f "$value" ]] || {
        echo "scheduled state reads require absolute SOPS document paths without %" >&2
        return 1
      }
    done
    printf -v monitor_env 'MONITOR_STATE_IDENTITY_SOPS_FILE=%q STATE_PASSPHRASE_SOPS_FILE=%q SOPS_AGE_KEY_FILE=%q' \
      "$MONITOR_STATE_IDENTITY_SOPS_FILE" "$STATE_PASSPHRASE_SOPS_FILE" "$SOPS_AGE_KEY_FILE"
    state_monitor_job '*/30 * * * *' burn-check vpn-burn
    state_monitor_job '7 3 * * *' asn-drift vpn-asn
    state_monitor_job '17 3 * * *' check-ip-reputation vpn-iprep
    state_monitor_job '37 3 * * *' probing-summary vpn-probing
  else
    echo "state monitors skipped (burn-check, asn-drift, check-ip-reputation, probing-summary): set MONITOR_STATE_IDENTITY_SOPS_FILE and STATE_PASSPHRASE_SOPS_FILE" >&2
  fi
  if [[ -n "$WARM_SPARE_ENV" ]]; then
    [[ -n "$monitor_env" || -n "$LIVENESS_CONFIG" ]] || { echo "warm spare requires state reader or liveness config" >&2; return 1; }
    liveness_env=""
    if [[ -n "$LIVENESS_CONFIG" ]]; then
      [[ -f "$LIVENESS_CONFIG" ]] || { echo "LIVENESS_CONFIG not found: $LIVENESS_CONFIG" >&2; return 1; }
      printf -v liveness_q '%q' "$LIVENESS_CONFIG"
      liveness_env=" LIVENESS_CONFIG=${liveness_q}"
    else
      echo "warm-spare watcher will use legacy TCP-only reachability; set LIVENESS_CONFIG for protocol quorum" >&2
    fi
    cat <<EOF
*/2 * * * *    cd ${repo_q} && ${monitor_env} PROVIDER=${provider_q} ENV=${env_q} GREEN_ENV=${warm_spare_q}${liveness_env} ./scripts/cron-log.sh vpn-spare make watch-spare
EOF
    echo "standalone monitor-protocol-liveness omitted: watch-spare owns this schedule" >&2
  elif [[ -n "$LIVENESS_CONFIG" ]]; then
    echo "watch-spare omitted: set WARM_SPARE_ENV to select the warm-spare watcher" >&2
    [[ -f "$LIVENESS_CONFIG" ]] || { echo "LIVENESS_CONFIG not found: $LIVENESS_CONFIG" >&2; return 1; }
    printf -v liveness_q '%q' "$LIVENESS_CONFIG"
    cat <<EOF
*/2 * * * *    cd ${repo_q} && SOPS_FILE=${sops_q} SOPS_AGE_KEY_FILE=${age_key_q} ./scripts/cron-log.sh vpn-liveness make monitor-protocol-liveness LIVENESS_CONFIG=${liveness_q}
EOF
  else
    echo "watch-spare and monitor-protocol-liveness omitted: set WARM_SPARE_ENV or LIVENESS_CONFIG" >&2
  fi
  if [[ -n "$PAYLOAD_THROTTLE_HOST" ]]; then
    # Owner-only state directory instead of a predictable name in
    # world-writable /tmp. The directory is created by ensure_log_dir on the
    # real install path only, so a --dry-run never mutates the filesystem.
    printf -v log_dir_q '%q' "$(payload_throttle_log_dir)"
    cat <<EOF
7 4 * * *      cd ${repo_q} && make probe-payload-throttle HOST=${payload_host_q} >>${log_dir_q}/payload-throttle.log 2>&1
EOF
  else
    echo "probe-payload-throttle omitted: set PAYLOAD_THROTTLE_HOST" >&2
  fi
  if [[ -n "$REALITY_TARGET_VANTAGE" ]]; then
    cat <<EOF
17 4 * * *     cd ${repo_q} && ENV=${env_q} VANTAGE=${vantage_q} ./scripts/cron-log.sh vpn-reality-target make monitor-reality-target
EOF
  else
    echo "REALITY target monitor skipped (monitor-reality-target): set REALITY_TARGET_VANTAGE to a filtered technical label" >&2
  fi
  if [[ -n "$STATE_IDENTITY_SOPS_FILE" ]]; then
    local identity_q passphrase_q backup_q inner_q
    [[ "$STATE_IDENTITY_SOPS_FILE" == /* && "$STATE_PASSPHRASE_SOPS_FILE" == /* &&
       -f "$STATE_IDENTITY_SOPS_FILE" && -f "$STATE_PASSPHRASE_SOPS_FILE" &&
       "$STATE_IDENTITY_SOPS_FILE$STATE_PASSPHRASE_SOPS_FILE" != *%* ]] || {
      echo "STATE_IDENTITY_SOPS_FILE and STATE_PASSPHRASE_SOPS_FILE must both name existing absolute files without %" >&2
      return 1
    }
    printf -v identity_q '%q' "$STATE_IDENTITY_SOPS_FILE"
    printf -v passphrase_q '%q' "$STATE_PASSPHRASE_SOPS_FILE"
    # The state key pair and passphrase exist only in the nested exec-env children.
    printf -v backup_q '%q' "PROVIDER=${PROVIDER} ENV=${env_q} make backup-state"
    printf -v inner_q '%q' "sops exec-env ${passphrase_q} ${backup_q}"
    cat <<EOF
47 3 * * *     cd ${repo_q} && SOPS_AGE_KEY_FILE=${age_key_q} ./scripts/cron-log.sh vpn-state sops exec-env ${identity_q} ${inner_q}
EOF
  else
    echo "state backup skipped (backup-state): set STATE_IDENTITY_SOPS_FILE and STATE_PASSPHRASE_SOPS_FILE" >&2
  fi
  if [[ -n "$SELF_STEAL_SOPS_FILE" || -n "$SELF_STEAL_DNS_ENV_FILE" ]]; then
    local steal_q steal_dns_q renewal_q
    [[ -f "$SELF_STEAL_SOPS_FILE" && -f "$SELF_STEAL_DNS_ENV_FILE" ]] || {
      echo "SELF_STEAL_SOPS_FILE and SELF_STEAL_DNS_ENV_FILE must both name existing files" >&2
      return 1
    }
    # cron runs from the repository and turns % into a newline.
    [[ "$SELF_STEAL_SOPS_FILE" == /* && "$SELF_STEAL_DNS_ENV_FILE" == /* &&
       "$SELF_STEAL_SOPS_FILE$SELF_STEAL_DNS_ENV_FILE" != *%* ]] || {
      echo "SELF_STEAL_SOPS_FILE and SELF_STEAL_DNS_ENV_FILE must be absolute paths without %" >&2
      return 1
    }
    printf -v steal_q '%q' "$SELF_STEAL_SOPS_FILE"
    printf -v steal_dns_q '%q' "$SELF_STEAL_DNS_ENV_FILE"
    # The DNS key exists only in the exec-env child; the command string is quoted twice.
    printf -v renewal_q '%q' "make renew-self-steal-cert SELF_STEAL_SOPS_FILE=${steal_q}"
    cat <<EOF
27 4 * * *     cd ${repo_q} && SOPS_AGE_KEY_FILE=${age_key_q} ./scripts/cron-log.sh vpn-self-steal-renewal sops exec-env ${steal_dns_q} ${renewal_q}
EOF
  else
    echo "self-steal renewal skipped (renew-self-steal-cert): set SELF_STEAL_SOPS_FILE and SELF_STEAL_DNS_ENV_FILE" >&2
  fi
  echo "${MARKER_END}"
}

strip_block() {
  awk -v b="$MARKER_BEGIN" -v e="$MARKER_END" '
    BEGIN { skip = 0 }
    $0 == b { if (skip) exit 1; skip = 1; next }
    $0 == e { if (!skip) exit 1; skip = 0; next }
    END { if (skip) exit 1 }
    !skip
  '
}

# Both the previous and current installer invoke one Make goal per entry. Nested
# sops commands quote spaces, so unescape them before reading the goal name.
managed_features() {
  awk -v b="$MARKER_BEGIN" -v e="$MARKER_END" '
    $0 == b { inside = 1; next }
    $0 == e { inside = 0; next }
    inside && /^(NTFY_URL|DOH_URL)=/ { sub(/=.*/, ""); print "setting " $0 }
    inside && /^[0-9*]/ {
      gsub(/\\/, "")
      if (match($0, /(^|[[:space:]\047])make[[:space:]]+[a-z][a-z0-9-]*/)) {
        goal = substr($0, RSTART, RLENGTH)
        sub(/^.*make[[:space:]]+/, "", goal)
        print goal
        if (goal == "watch-spare" && /LIVENESS_CONFIG=/) print "watch-spare protocol quorum"
      }
    }
  ' | LC_ALL=C sort -u
}

if (( ! REMOVE )); then
  block="$(make_block "$REPO_ROOT")"
  if (( DRY_RUN && ! PREVIEW )); then
    echo "[dry-run] would write the following block to crontab:"
    echo
    echo "$block"
    exit 0
  fi
fi

# Collect the entire table before starting a writer. A failed read can return
# partial stdout. Vixie cron, Cronie and macOS report an absent table on stderr.
work="$(mktemp -d "${TMPDIR:-/tmp}/vpn-crontab.XXXXXXXX")"
trap 'rm -rf -- "$work"' EXIT
if LC_ALL=C crontab -l > "$work/current" 2> "$work/error"; then
  :
else
  status=$?
  missing="no crontab for $(id -un)"
  diagnostic="$(cat "$work/error")"
  if [[ $status == 1 && ! -s "$work/current" &&
        ( "$diagnostic" == "$missing" || "$diagnostic" == "crontab: $missing" ) ]]; then
    : > "$work/current"
  else
    cat "$work/error" >&2
    echo "cannot read current crontab (exit $status); refusing to replace it" >&2
    exit "$status"
  fi
fi

strip_block < "$work/current" > "$work/next"
if (( REMOVE )); then
  if (( DRY_RUN || PREVIEW )); then
    echo "[dry-run] would strip vpn-deploy block from crontab"
    cat "$work/next"
  elif cmp -s "$work/current" "$work/next"; then
    echo "no vpn-deploy block in crontab"
  else
    crontab - < "$work/next"
    echo "vpn-deploy cron block removed"
  fi
  exit 0
fi

managed_features < "$work/current" > "$work/installed"
managed_features <<< "$block" > "$work/proposed"
removed="$(LC_ALL=C comm -23 "$work/installed" "$work/proposed")"
if [[ -n "$removed" ]]; then
  printf 'Removed by this configuration:\n%s\n' "$removed" >&2
else
  echo 'No scheduled jobs or settings will be removed.' >&2
fi
if (( PREVIEW )); then
  printf '%s\n' "$block"
  exit 0
fi
if [[ -n "$removed" && "$ALLOW_REMOVALS" == 0 ]]; then
  echo "restore the missing settings or confirm the preview with --allow-removals" >&2
  exit 1
fi
[[ -n "$PAYLOAD_THROTTLE_HOST" ]] && ensure_log_dir
printf '%s\n' "$block" >> "$work/next"
crontab - < "$work/next"
echo "vpn-deploy cron block installed:"
printf '%s\n' "$block"

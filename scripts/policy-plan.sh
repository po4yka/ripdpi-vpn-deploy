#!/usr/bin/env bash
set -euo pipefail
REPO_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
PROVIDER="${PROVIDER:-upcloud}"
ENV="${ENV:-prod}"
case "$PROVIDER" in upcloud|hetzner|vultr|scaleway) ROOT_DIR="terraform/providers/${PROVIDER}" ;; egress-proxy|porkbun) ROOT_DIR="terraform/ops/${PROVIDER}" ;; *) exit 2 ;; esac
[[ "$ENV" =~ ^[A-Za-z0-9][A-Za-z0-9-]*$ ]] || exit 2
[[ $# == 1 && ( "$1" == check || "$1" == apply ) ]] || {
  echo 'usage: policy-plan.sh check|apply' >&2
  exit 2
}
for override in _destroy_override.tf _observability_cleanup_override.tf; do
  [[ ! -e "${REPO_ROOT}/${ROOT_DIR}/${override}" ]] || {
    echo "refusing: ${ROOT_DIR}/${override} disables prevent_destroy; a destroy is running or crashed" >&2
    exit 1
  }
done
PLAN_SOURCE="${TF_PLAN_FILE:-${REPO_ROOT}/${ROOT_DIR}/${ENV}.tfplan}"
[[ "$PLAN_SOURCE" == /* ]] || { echo 'TF_PLAN_FILE must be absolute' >&2; exit 2; }
[[ -f "$PLAN_SOURCE" && ! -L "$PLAN_SOURCE" ]] || {
  echo 'saved plan is missing or is not a regular non-symlink file' >&2
  exit 1
}
umask 077
work="$(mktemp -d "${TMPDIR:-/tmp}/vpn-policy-plan.XXXXXX")"
trap 'rm -rf -- "$work"' EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
work="$(cd "$work" && pwd -P)"
cp "$PLAN_SOURCE" "$work/plan.tfplan"
chmod 0400 "$work/plan.tfplan"
export PROVIDER ENV
plan_sha256() {
  python3 -c 'import hashlib, sys; print(hashlib.file_digest(sys.stdin.buffer, "sha256").hexdigest())' < "$work/plan.tfplan"
}
digest="$(plan_sha256)"
approval="${PROVIDER}/${ENV}:${digest}"
if [[ "$1" == apply && "${TF_PLAN_APPROVAL:-}" != "$approval" ]]; then
  echo "missing or mismatched TF_PLAN_APPROVAL. Review the selected plan again." >&2
  exit 2
fi
"$REPO_ROOT/scripts/terraform-env.sh" show -json "$work/plan.tfplan" |
  "$REPO_ROOT/scripts/check-tf-plan.sh" -
if [[ "$1" == check ]]; then
  "$REPO_ROOT/scripts/terraform-env.sh" show -no-color "$work/plan.tfplan"
fi
[[ "$(plan_sha256)" == "$digest" ]] || { echo "private plan changed during the policy check" >&2; exit 1; }
if [[ "$1" == apply ]]; then
  "$REPO_ROOT/scripts/terraform-env.sh" apply "$work/plan.tfplan"
  if cmp -s -- "$PLAN_SOURCE" "$work/plan.tfplan"; then
    rm -f -- "$PLAN_SOURCE"
  fi
else
  if [[ -n "${TF_PLAN_APPROVAL_FILE:-}" ]]; then
    python3 - "$TF_PLAN_APPROVAL_FILE" "$approval" <<'PY'
import os
import stat
import sys
from pathlib import Path

path = Path(sys.argv[1])
parent = path.parent.lstat()
if (not path.is_absolute() or not stat.S_ISDIR(parent.st_mode)
        or parent.st_uid != os.getuid() or stat.S_IMODE(parent.st_mode) != 0o700):
    sys.exit("plan approval requires a private directory")
with path.open("x", encoding="ascii") as stream:
    stream.write(sys.argv[2] + "\n")
PY
  fi
  printf 'TF_PLAN_APPROVAL=%s\n' "$approval"
fi

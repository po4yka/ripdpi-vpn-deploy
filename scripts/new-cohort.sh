#!/usr/bin/env bash
set -euo pipefail

NEW_ENV="${1:-}"
NEW_ZONE="${2:-}"
PROVIDER="${PROVIDER:-upcloud}"
SOURCE_ENV="${SOURCE_ENV:-prod}"

if [[ -z "$NEW_ENV" ]]; then
  echo "usage: $0 <new_env> [new_zone]" >&2
  exit 1
fi
if [[ ! "$NEW_ENV" =~ ^[A-Za-z0-9][A-Za-z0-9-]*$ ]]; then
  echo "new_env must be a hostname-safe suffix: letters, numbers, hyphens" >&2
  exit 1
fi

if [[ ! "$SOURCE_ENV" =~ ^[A-Za-z0-9][A-Za-z0-9-]*$ || "$SOURCE_ENV" == "default" || "$NEW_ENV" == "default" ]]; then
  echo 'default is reserved for prod; source and new environments must be valid distinct names' >&2
  exit 1
fi

REPO_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
SRC="$(python3 "${REPO_ROOT}/scripts/tofu_tfvars.py" "$PROVIDER" "$SOURCE_ENV")"
DST="$(python3 "${REPO_ROOT}/scripts/tofu_tfvars.py" "$PROVIDER" "$NEW_ENV")"

if [[ ! -f "$SRC" ]]; then
  echo "missing source tfvars: $SRC" >&2
  exit 1
fi
if [[ -f "$DST" ]]; then
  echo "destination already exists: $DST" >&2
  exit 1
fi

work="$(mktemp "$(dirname -- "$DST")/.new-cohort.XXXXXX")"
trap 'rm -f -- "$work"' EXIT
cp "$SRC" "$work"

tfvar_string() {
  local key="$1"
  local file="$2"
  python3 - "$key" "$file" <<'PY'
import re
import sys

key, path = sys.argv[1:]
pattern = re.compile(rf'^(\s*{re.escape(key)}\s*=\s*")([^"]*)(".*)$', re.MULTILINE)
text = open(path, encoding="utf-8").read()
match = pattern.search(text)
if not match:
    raise SystemExit(f"missing {key} in {path}")
print(match.group(2))
PY
}

set_tfvar_string() {
  local key="$1"
  local value="$2"
  local file="$3"
  python3 - "$key" "$value" "$file" <<'PY'
import re
import sys

key, value, path = sys.argv[1:]
escaped = value.replace("\\", "\\\\").replace('"', '\\"')
pattern = re.compile(rf'^(\s*{re.escape(key)}\s*=\s*")([^"]*)(".*)$', re.MULTILINE)
text = open(path, encoding="utf-8").read()
new_text, count = pattern.subn(lambda m: f"{m.group(1)}{escaped}{m.group(3)}", text, count=1)
if count != 1:
    raise SystemExit(f"missing {key} in {path}")
open(path, "w", encoding="utf-8").write(new_text)
PY
}

server_name="$(tfvar_string server_name "$work")"
set_tfvar_string server_name "${server_name}-${NEW_ENV}" "$work"

if [[ -n "$NEW_ZONE" ]]; then
  set_tfvar_string zone "$NEW_ZONE" "$work"
fi
mv -f -- "$work" "$DST"

cat <<EOF
created: $DST

Next steps:
  1. Edit $DST — at minimum verify server_name uniqueness, and consider a
     different storage_template or plan if needed.
  2. Provision and deploy:
       export PROVIDER=${PROVIDER} ENV=${NEW_ENV}
       make init
       make plan
       Review the changes and set reviewed_plan to the printed TF_PLAN_APPROVAL value.
       make apply TF_PLAN_APPROVAL="\$reviewed_plan"
       make inventory
       # Authenticate and pin the public SSH identity before make wait.
       make wait
  3. Select the cohort and exact inventory alias. Follow docs/how-to/restore.md
     (Fresh-node prerequisites): install SSH recovery, bootstrap Tailnet, render
     inventory with its confirmed handoff, migrate SSH ownership and prepare
     private contexts, promotion and fresh failure-receipt mappings.
  4. Follow docs/how-to/deploy.md for separate dry-run, deploy and verify steps.
EOF
if [[ "$PROVIDER" == hetzner ]]; then
  echo "Hetzner keeps one SSH key per fingerprint in a project: set a distinct first admin_ssh_public_keys entry in $DST. Keep the shared inventory management public key in the list for Green SSH."
fi

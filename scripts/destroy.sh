#!/usr/bin/env bash
set -euo pipefail

ORIGINAL_ARGS=("$@")

NON_INTERACTIVE=false
STAGING_MANIFEST=""
POST_DESTROY_EVIDENCE=""
SAVE_PLAN=""
SAVED_PLAN=""
while [[ $# -gt 0 ]]; do
  case "$1" in
    --non-interactive) NON_INTERACTIVE=true ;;
    --staging-manifest)
      [[ $# -ge 2 ]] || { echo "--staging-manifest requires a path" >&2; exit 2; }
      STAGING_MANIFEST="$2"
      shift
      ;;
    --post-destroy-evidence)
      [[ $# -ge 2 ]] || { echo "--post-destroy-evidence requires a path" >&2; exit 2; }
      POST_DESTROY_EVIDENCE="$2"
      shift
      ;;
    --save-plan|--apply-saved-plan)
      [[ $# -ge 2 && "$2" == /* ]] || { echo "$1 requires an absolute path" >&2; exit 2; }
      if [[ "$1" == --save-plan ]]; then SAVE_PLAN="$2"; else SAVED_PLAN="$2"; fi
      shift
      ;;
    *) echo "usage: $0 [--non-interactive] [--staging-manifest PATH --post-destroy-evidence PATH] [--save-plan PATH | --apply-saved-plan PATH]" >&2; exit 2 ;;
  esac
  shift
done

PROVIDER="${PROVIDER:-upcloud}"
ENV="${ENV:-prod}"
REPO_ROOT="$(cd "$(dirname "$0")/.." && pwd)"

case "$PROVIDER" in
  upcloud) DESTROY_RESOURCE="upcloud_server.vpn" ;;
  hetzner) DESTROY_RESOURCE="hcloud_server.vpn" ;;
  vultr) DESTROY_RESOURCE="vultr_instance.vpn" ;;
  scaleway) DESTROY_RESOURCE="scaleway_instance_server.vpn" ;;
  *) echo "unsupported PROVIDER for destroy: $PROVIDER" >&2; exit 2 ;;
esac

TF_DIR="${REPO_ROOT}/terraform/providers/${PROVIDER}"
INV="${REPO_ROOT}/ansible/inventory/generated.ini"
OVERRIDE="${TF_DIR}/_destroy_override.tf"
TFVARS="$(python3 "${REPO_ROOT}/scripts/tofu_tfvars.py" "$PROVIDER" "$ENV")"
STAGING_GUARD="${REPO_ROOT}/scripts/staging-cleanup-guard.py"
STAGING_GUARDED=false

if [[ "$ENV" =~ ^ci-staging-[A-Za-z0-9][A-Za-z0-9-]*$ ]]; then
  STAGING_GUARDED=true
  if [[ "$PROVIDER" != "upcloud" && "$PROVIDER" != "vultr" ]]; then
    echo "UUID-bound staging cleanup supports only upcloud or vultr" >&2
    exit 2
  fi
  if [[ "$PROVIDER" == "vultr" ]]; then
    STAGING_GUARD="${REPO_ROOT}/scripts/vultr-staging-cleanup-guard.py"
  fi
  if [[ -z "$STAGING_MANIFEST" || -z "$POST_DESTROY_EVIDENCE" ]]; then
    echo "ci-staging cleanup requires --staging-manifest and --post-destroy-evidence" >&2
    exit 2
  fi
elif [[ -n "$STAGING_MANIFEST" || -n "$POST_DESTROY_EVIDENCE" ]]; then
  echo "staging cleanup arguments require a ci-staging-* environment" >&2
  exit 2
fi
if [[ -n "$SAVE_PLAN" && -n "$SAVED_PLAN" ]]; then
  echo "--save-plan and --apply-saved-plan exclude each other" >&2
  exit 2
fi
REVIEWED=false
if [[ -n "$SAVE_PLAN" || -n "$SAVED_PLAN" ]]; then
  if [[ "$STAGING_GUARDED" == "true" ]]; then
    echo "saved destroy plans are not available for ci-staging-* environments" >&2
    exit 2
  fi
  if [[ -n "$SAVED_PLAN" && ( ! -f "$SAVED_PLAN" || -L "$SAVED_PLAN" ) ]]; then
    echo "the saved destroy plan is not a regular file" >&2
    exit 1
  fi
  REVIEWED=true
fi

if [[ "$STAGING_GUARDED" == "true" && -z "${VPN_STAGING_LOCK_FD:-}" ]]; then
  exec python3 "${REPO_ROOT}/scripts/staging_lifecycle.py" run-destroy \
    --manifest "$STAGING_MANIFEST" -- "${ORIGINAL_ARGS[@]}"
fi

if [[ ! -d "$TF_DIR" ]]; then
  echo "no terraform root: $TF_DIR" >&2
  exit 1
fi

DESTROY_LOCK="${TF_DIR}/_destroy_override.lock"
[[ ! -L "$DESTROY_LOCK" ]] || { echo "unsafe destroy lock: ${DESTROY_LOCK}" >&2; exit 1; }
exec {DESTROY_LOCK_FD}<>"$DESTROY_LOCK"
if ! python3 "${REPO_ROOT}/scripts/private-operator-lock.py" "$DESTROY_LOCK" "$DESTROY_LOCK_FD"; then
  echo "error: another destroy of a ${PROVIDER} environment is in progress (${DESTROY_LOCK} is held)." >&2
  echo "Wait for it to finish, then retry." >&2
  exit 1
fi

if [[ -e "$OVERRIDE" ]]; then
  echo "error: ${OVERRIDE} already exists." >&2
  echo "A previous destroy crashed before its cleanup ran, so prevent_destroy" >&2
  echo "is currently disabled for this root. Inspect the file, confirm no" >&2
  echo "tofu run is in progress, and remove it manually before retrying:" >&2
  echo "  rm ${OVERRIDE}" >&2
  exit 1
fi

if [[ ! -f "$TFVARS" ]]; then
  echo "no tfvars: $TFVARS" >&2
  exit 1
fi

if [[ "$NON_INTERACTIVE" == "true" && ! "$ENV" =~ ^ci-[A-Za-z0-9][A-Za-z0-9-]*$ ]]; then
  echo "--non-interactive is restricted to validated ci-* environments" >&2
  exit 2
fi

PRIVATE_PLAN_DIR=""
PLAN_PATH="${SAVE_PLAN:-${ENV}.destroy.tfplan}"
PLAN_INPUT="${SAVED_PLAN:-$PLAN_PATH}"
PLAN_FD=""
STAGING_EVIDENCE_RESERVED=false
APPLY_STARTED=false
cleanup() {
  rm -f "$OVERRIDE"
  if [[ -n "$PRIVATE_PLAN_DIR" ]]; then
    rm -rf "$PRIVATE_PLAN_DIR"
  elif [[ "$REVIEWED" != "true" ]]; then
    rm -f "${TF_DIR}/${PLAN_PATH}"
  fi
  if [[ "$STAGING_EVIDENCE_RESERVED" == "true" && "$APPLY_STARTED" != "true" ]]; then
    "$STAGING_GUARD" release-evidence \
      --manifest "$STAGING_MANIFEST" \
      --evidence-output "$POST_DESTROY_EVIDENCE" \
      --expected-provider "$PROVIDER" \
      --expected-environment "$ENV" \
      || echo "warning: staging evidence reservation requires manual inspection" >&2
  fi
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

cat <<EOF

DANGER: this will destroy the VPS and firewall managed by:
  ${TF_DIR}
  ENV=${ENV}

Existing clients on this node will lose connectivity. The Terraform state
file will record the destruction; back it up first if you want to keep an
audit trail.

EOF

expected="$(sed -nE 's/^server_name[[:space:]]*=[[:space:]]*"([^"]+)".*/\1/p' "$TFVARS" | head -1)"
if [[ -z "$expected" ]]; then
  echo "no quoted server_name in ${TFVARS}; refusing destroy without a hostname to confirm" >&2
  exit 1
fi
if [[ "$REVIEWED" == "true" ]]; then
  echo "merged destroy request accepted for ${ENV} (${expected})"
elif [[ "$NON_INTERACTIVE" == "true" ]]; then
  echo "CI destroy authorization accepted for ${ENV} (${expected})"
else
  read -r -p "Type the server hostname to confirm (Ctrl-C to abort): " typed
  if [[ "$typed" != "$expected" ]]; then
    echo "hostname mismatch (expected: $expected) — aborting" >&2
    exit 1
  fi

  read -r -p "Type DESTROY to proceed: " word
  if [[ "$word" != "DESTROY" ]]; then
    echo "aborted"
    exit 1
  fi
fi

if [[ "$STAGING_GUARDED" == "true" ]]; then
  RECOVERY_RESULT="$("$STAGING_GUARD" recover-evidence \
    --manifest "$STAGING_MANIFEST" \
    --evidence-output "$POST_DESTROY_EVIDENCE" \
    --expected-provider "$PROVIDER" \
    --expected-environment "$ENV")"
  if [[ "$RECOVERY_RESULT" == "staging provider absence verified" ]]; then
    env ENV="$ENV" PROVIDER="$PROVIDER" \
      "${REPO_ROOT}/scripts/audit-log.sh" append-best-effort \
        --action staging-destroy \
        --env "$ENV" \
        --provider "$PROVIDER" \
        --note exact-owned-resources-absent
    echo "previous staging destroy absence verified"
    exit 0
  fi
  "$STAGING_GUARD" authorize-reserve-evidence \
    --manifest "$STAGING_MANIFEST" \
    --evidence-output "$POST_DESTROY_EVIDENCE" \
    --expected-provider "$PROVIDER" \
    --expected-environment "$ENV"
  STAGING_EVIDENCE_RESERVED=true
  PRIVATE_PLAN_DIR="$(mktemp -d "${TMPDIR:-/tmp}/vpn-staging-cleanup.XXXXXX")"
  PRIVATE_PLAN_DIR="$(CDPATH='' cd -- "$PRIVATE_PLAN_DIR" && pwd -P)"
  chmod 0700 "$PRIVATE_PLAN_DIR"
  umask 077
  PLAN_PATH="${PRIVATE_PLAN_DIR}/destroy.tfplan"
fi

cat > "$OVERRIDE" <<EOF
# Generated by scripts/destroy.sh — removed automatically when destroy completes.
# Disables prevent_destroy on the VPS so terraform destroy can proceed.
resource "${DESTROY_RESOURCE%%.*}" "${DESTROY_RESOURCE#*.}" {
  lifecycle {
    prevent_destroy = false
  }
}
EOF

LOCK_ARGS=()
[[ -z "$SAVE_PLAN" ]] || LOCK_ARGS=(-lock=false)
if [[ -z "$SAVED_PLAN" ]]; then
  env PROVIDER="$PROVIDER" ENV="$ENV" VPN_DESTROY_OVERRIDE_OWNER=1 "${REPO_ROOT}/scripts/terraform-env.sh" plan -destroy \
    "${LOCK_ARGS[@]}" -var-file="$TFVARS" \
    -out="$PLAN_PATH"
fi

if [[ "$STAGING_GUARDED" == "true" ]]; then
  if [[ ! -f "$PLAN_PATH" || -L "$PLAN_PATH" ]]; then
    echo "staging destroy plan is not a private regular file" >&2
    exit 1
  fi
  chmod 0600 "$PLAN_PATH"
  exec {PLAN_FD}<"$PLAN_PATH"
  rm -f "$PLAN_PATH"
  PLAN_INPUT="/dev/fd/${PLAN_FD}"
  if [[ "$PROVIDER" == "vultr" ]]; then
    "$STAGING_GUARD" validate-plan \
      --manifest "$STAGING_MANIFEST" \
      --evidence-output "$POST_DESTROY_EVIDENCE" \
      --fd-number "$PLAN_FD" \
      --expected-provider "$PROVIDER" \
      --expected-environment "$ENV"
  else
    PLAN_VIEW="${PRIVATE_PLAN_DIR}/destroy-plan.json"
    env PROVIDER="$PROVIDER" ENV="$ENV" "${REPO_ROOT}/scripts/terraform-env.sh" show -json "$PLAN_INPUT" > "$PLAN_VIEW"
    chmod 0600 "$PLAN_VIEW"
    "$STAGING_GUARD" validate-plan \
      --manifest "$STAGING_MANIFEST" \
      --plan-view "$PLAN_VIEW" \
      --evidence-output "$POST_DESTROY_EVIDENCE" \
      --expected-provider "$PROVIDER" \
      --expected-environment "$ENV"
  fi
  "$STAGING_GUARD" rewind-plan-fd --fd-number "$PLAN_FD"
else
  if ! env PROVIDER="$PROVIDER" ENV="$ENV" "${REPO_ROOT}/scripts/terraform-env.sh" show -json "$PLAN_INPUT" \
    | jq -e --arg resource "$DESTROY_RESOURCE" '
        any(.resource_changes[]?; .address == $resource and (.change.actions | index("delete")))
      ' >/dev/null; then
    echo "destroy plan does not delete expected resource ${DESTROY_RESOURCE}; refusing apply" >&2
    exit 1
  fi
  if [[ "$REVIEWED" == "true" ]] && ! env PROVIDER="$PROVIDER" ENV="$ENV" "${REPO_ROOT}/scripts/terraform-env.sh" show -json "$PLAN_INPUT" \
    | jq -e 'all(.resource_changes[]? | select(.mode != "data"); .change.actions == ["delete"] or .change.actions == ["no-op"])' >/dev/null; then
    echo "the saved plan changes resources other than by deleting them; refusing a non-destroy plan" >&2
    exit 1
  fi
fi

if [[ -n "$SAVE_PLAN" ]]; then
  echo "saved the destroy plan of ${ENV} (${expected}); it applies only after the request merges"
  exit 0
fi

if [[ "$NON_INTERACTIVE" != "true" && "$REVIEWED" != "true" ]]; then
  read -r -p "Apply this destroy plan? [yes/NO]: " final
  if [[ "$final" != "yes" ]]; then
    echo "aborted"
    exit 1
  fi
fi

if [[ "$STAGING_GUARDED" == "true" ]]; then
  if [[ "$PROVIDER" != "vultr" ]]; then
    "$STAGING_GUARD" mark-apply-started \
      --manifest "$STAGING_MANIFEST" \
      --evidence-output "$POST_DESTROY_EVIDENCE" \
      --expected-provider "$PROVIDER" \
      --expected-environment "$ENV"
    APPLY_STARTED=true
  fi
fi
if [[ "$STAGING_GUARDED" == "true" && "$PROVIDER" == "vultr" ]]; then
  env \
    PROVIDER="$PROVIDER" \
    ENV="$ENV" \
    VPN_DESTROY_OVERRIDE_OWNER=1 \
    VULTR_STAGING_MARK_APPLY=true \
    VULTR_STAGING_PLAN_FD="$PLAN_FD" \
    VULTR_STAGING_MANIFEST="$STAGING_MANIFEST" \
    VULTR_STAGING_EVIDENCE="$POST_DESTROY_EVIDENCE" \
    "${REPO_ROOT}/scripts/terraform-env.sh" apply "$PLAN_INPUT"
else
  env PROVIDER="$PROVIDER" ENV="$ENV" VPN_DESTROY_OVERRIDE_OWNER=1 \
    "${REPO_ROOT}/scripts/terraform-env.sh" apply "$PLAN_INPUT"
fi
APPLY_STARTED=true
if [[ -n "$PLAN_FD" ]]; then
  exec {PLAN_FD}<&-
fi

if [[ "$STAGING_GUARDED" == "true" ]]; then
  if [[ "$PROVIDER" == "upcloud" ]]; then
    STAGING_VERIFY="verify-upcloud-absence"
  else
    STAGING_VERIFY="verify-vultr-absence"
  fi
  "$STAGING_GUARD" "$STAGING_VERIFY" \
    --manifest "$STAGING_MANIFEST" \
    --evidence-output "$POST_DESTROY_EVIDENCE" \
    --expected-provider "$PROVIDER" \
    --expected-environment "$ENV"
  env ENV="$ENV" PROVIDER="$PROVIDER" \
    "${REPO_ROOT}/scripts/audit-log.sh" append-best-effort \
      --action staging-destroy \
      --env "$ENV" \
      --provider "$PROVIDER" \
      --note exact-owned-resources-absent
fi

if [[ "$STAGING_GUARDED" != "true" && "$REVIEWED" != "true" ]]; then
  rm -f "${TF_DIR}/${PLAN_PATH}"
fi
if [[ "$STAGING_GUARDED" != "true" ]]; then
  env ENV="$ENV" PROVIDER="$PROVIDER" \
    "${REPO_ROOT}/scripts/audit-log.sh" append-best-effort \
      --action destroy \
      --env "$ENV" \
      --provider "$PROVIDER" \
      --note "hostname=${expected} resource=${DESTROY_RESOURCE}"
fi

if [[ "$STAGING_GUARDED" != "true" && -f "$INV" ]]; then
  other_hosts="$(awk -v own=" provider=${PROVIDER} env=${ENV} " \
    '/ provider=[^ ]+ env=[^ ]+( |$)/ && index($0 " ", own) == 0 { n++ } END { print n + 0 }' "$INV")"
  if (( other_hosts == 0 )); then
    rm -f "$INV"
    echo "removed $INV"
  else
    echo "kept $INV: it lists ${other_hosts} other host(s). Render it again without ${PROVIDER}:${ENV} (make inventory HOSTS=...) before the next fleet command."
  fi
fi

cat <<'EOF'

Destroyed. The Terraform state still records the destruction; on the next
plan it will be empty. Ensure you've kept an encrypted backup of the
pre-destroy state if you might want to forensically inspect what existed:

    PROVIDER=… ENV=… ./scripts/backup-tf-state.sh

(The backup reads the current remote state. After destroy, it shows nothing
useful; bucket versions keep the pre-destroy state for the retention period.)
EOF

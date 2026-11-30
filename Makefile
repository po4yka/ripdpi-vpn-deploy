# Checkout discovery must run before operator configuration is parsed.
# Clear inherited Make inputs before invocation, as documented in AGENTS.md.
ifeq ($(MAKECMDGOALS),workspace-status)
ifneq ($(strip $(foreach variable,$(.VARIABLES),$(if $(filter command line,$(origin $(variable))),$(variable)))),)
$(error workspace-status does not accept command-line variables)
endif
.PHONY: workspace-status
workspace-status:
	@python3 scripts/workspace-status.py
else ifneq ($(filter check-prereqs,$(MAKECMDGOALS)),)
ifneq ($(words $(MAKECMDGOALS)),1)
$(error prerequisite diagnostics requires exactly one goal)
endif
ifneq ($(strip $(foreach variable,$(.VARIABLES),$(if $(filter command line,$(origin $(variable))),$(variable)))),)
$(error prerequisite diagnostics does not accept command-line variables)
endif
.PHONY: check-prereqs
check-prereqs:
	@python3 scripts/check-prereqs.py
else ifneq ($(filter maintenance release-inputs operator-kit routine-backup operator-schedule,$(MAKECMDGOALS)),)
ifneq ($(words $(MAKECMDGOALS)),1)
$(error operator automation requires exactly one goal)
endif
_OPERATOR_ALLOWED := ACTION CONFIG OUTPUT PLAN APPROVAL ARCHIVE PROFILE JOB
_OPERATOR_COMMAND := $(foreach variable,$(.VARIABLES),$(if $(filter command line override,$(origin $(variable))),$(variable)))
ifneq ($(strip $(filter-out $(_OPERATOR_ALLOWED),$(_OPERATOR_COMMAND))),)
$(error operator automation accepts only its documented private paths and review digest)
endif
override OPERATOR_JOB_LITERAL := $(value JOB)
override OPERATOR_ACTION_LITERAL := $(value ACTION)
override OPERATOR_CONFIG_LITERAL := $(value CONFIG)
override OPERATOR_OUTPUT_LITERAL := $(value OUTPUT)
override OPERATOR_PLAN_LITERAL := $(value PLAN)
override OPERATOR_APPROVAL_LITERAL := $(value APPROVAL)
override OPERATOR_ARCHIVE_LITERAL := $(value ARCHIVE)
override OPERATOR_PROFILE_LITERAL := $(value PROFILE)
export OPERATOR_ACTION_LITERAL OPERATOR_CONFIG_LITERAL OPERATOR_OUTPUT_LITERAL
export OPERATOR_PLAN_LITERAL OPERATOR_APPROVAL_LITERAL OPERATOR_ARCHIVE_LITERAL
export OPERATOR_PROFILE_LITERAL OPERATOR_JOB_LITERAL
unexport ACTION CONFIG OUTPUT PLAN APPROVAL ARCHIVE PROFILE JOB MAKEFILES MAKEFLAGS GNUMAKEFLAGS MFLAGS
MAKEOVERRIDES :=
override _OPERATOR_PYTHON := $(if $(shell command -v mise 2>/dev/null),mise exec -- python3,python3)
.PHONY: maintenance release-inputs operator-kit routine-backup operator-schedule
operator-schedule:
	@set -eu; \
	  case "$${OPERATOR_ACTION_LITERAL}" in prepare|render|install|remove|run|status) ;; *) echo 'ACTION=prepare|render|install|remove|run|status required' >&2; exit 2 ;; esac; \
	  set -- "$${OPERATOR_ACTION_LITERAL}" "--config=$${OPERATOR_CONFIG_LITERAL}"; \
	  if test -n "$${OPERATOR_OUTPUT_LITERAL}"; then set -- "$$@" "--output=$${OPERATOR_OUTPUT_LITERAL}"; fi; \
	  if test -n "$${OPERATOR_JOB_LITERAL}"; then set -- "$$@" "--job=$${OPERATOR_JOB_LITERAL}"; fi; \
	  exec $(_OPERATOR_PYTHON) scripts/operator-schedule.py "$$@"
routine-backup:
	@exec $(_OPERATOR_PYTHON) scripts/operator-context.py "--profile=$${OPERATOR_PROFILE_LITERAL}" "--config=$${OPERATOR_CONFIG_LITERAL}" "--output=$${OPERATOR_OUTPUT_LITERAL}"
maintenance:
	@set -eu; \
	  case "$${OPERATOR_ACTION_LITERAL}" in generate|prepare|preview|check|start|resume|status) ;; *) echo 'ACTION=generate|prepare|preview|check|start|resume|status required' >&2; exit 2 ;; esac; \
	  set -- "$${OPERATOR_ACTION_LITERAL}" "--plan=$${OPERATOR_PLAN_LITERAL}"; \
	  if test -n "$${OPERATOR_CONFIG_LITERAL}"; then set -- "$$@" "--config=$${OPERATOR_CONFIG_LITERAL}"; fi; \
	  if test -n "$${OPERATOR_APPROVAL_LITERAL}"; then set -- "$$@" "--approval=$${OPERATOR_APPROVAL_LITERAL}"; fi; \
	  exec $(_OPERATOR_PYTHON) scripts/fleet-maintenance.py "$$@"
release-inputs:
	@set -eu; \
	  case "$${OPERATOR_ACTION_LITERAL}" in prepare|verify) ;; *) echo 'ACTION=prepare|verify required' >&2; exit 2 ;; esac; \
	  set -- "$${OPERATOR_ACTION_LITERAL}" "--config=$${OPERATOR_CONFIG_LITERAL}"; \
	  if test -n "$${OPERATOR_OUTPUT_LITERAL}"; then set -- "$$@" "--output=$${OPERATOR_OUTPUT_LITERAL}"; fi; \
	  exec $(_OPERATOR_PYTHON) scripts/release-inputs.py "$$@"
operator-kit:
	@set -eu; \
	  case "$${OPERATOR_ACTION_LITERAL}" in audit|seal|backup|verify) ;; *) echo 'ACTION=audit|seal|backup|verify required' >&2; exit 2 ;; esac; \
	  set -- "$${OPERATOR_ACTION_LITERAL}" "--config=$${OPERATOR_CONFIG_LITERAL}"; \
	  if test -n "$${OPERATOR_OUTPUT_LITERAL}"; then set -- "$$@" "--output=$${OPERATOR_OUTPUT_LITERAL}"; fi; \
	  if test -n "$${OPERATOR_ARCHIVE_LITERAL}"; then set -- "$$@" "--archive=$${OPERATOR_ARCHIVE_LITERAL}"; fi; \
	  exec $(_OPERATOR_PYTHON) scripts/operator-kit.py "$$@"
else ifneq ($(filter operator-release-check operator-diagnostics operator-kit-check operator-kit-seal operator-kit-verify-backup,$(MAKECMDGOALS)),)
ifneq ($(words $(MAKECMDGOALS)),1)
$(error operator maintenance requires exactly one goal)
endif
ifneq ($(strip $(foreach variable,$(.VARIABLES),$(if $(filter command line,$(origin $(variable))),$(variable)))),)
$(error operator maintenance uses environment inputs, not command-line variables)
endif
.PHONY: operator-release-check operator-diagnostics operator-kit-check operator-kit-seal operator-kit-verify-backup
operator-release-check operator-diagnostics operator-kit-check operator-kit-seal operator-kit-verify-backup:
	@python3 scripts/operator-maintenance.py "$@"
else ifneq ($(filter repository-policy-plan repository-policy-apply,$(MAKECMDGOALS)),)
ifneq ($(words $(MAKECMDGOALS)),1)
$(error repository policy requires exactly one make goal)
endif
ifneq ($(strip $(foreach variable,$(.VARIABLES),$(if $(filter command line,$(origin $(variable))),$(variable)))),)
$(error repository policy does not accept command-line variables)
endif
.PHONY: repository-policy-plan repository-policy-apply
repository-policy-plan:
	@python3 scripts/configure-repository.py
repository-policy-apply:
	@python3 scripts/configure-repository.py --apply
else ifneq ($(filter recovery,$(MAKECMDGOALS)),)
ifneq ($(MAKECMDGOALS),recovery)
$(error recovery requires exactly one make goal)
endif
override RECOVERY_ACTION_LITERAL := $(value ACTION)
override RECOVERY_MANIFEST_LITERAL := $(value RECOVERY_MANIFEST)
override RECOVERY_APPROVAL_LITERAL := $(value RECOVERY_APPROVAL)
export RECOVERY_ACTION_LITERAL RECOVERY_MANIFEST_LITERAL RECOVERY_APPROVAL_LITERAL
unexport ACTION RECOVERY_MANIFEST RECOVERY_APPROVAL MAKEFLAGS MFLAGS
MAKEOVERRIDES :=
.PHONY: recovery
recovery:
	@set -eu; \
	  case "$${RECOVERY_ACTION_LITERAL}" in run|resume|status) ;; *) echo 'ACTION=run|resume|status required' >&2; exit 2 ;; esac; \
	  test -n "$${RECOVERY_MANIFEST_LITERAL}" || { echo 'RECOVERY_MANIFEST required' >&2; exit 2; }; \
	  set -- "$${RECOVERY_ACTION_LITERAL}" "--manifest=$${RECOVERY_MANIFEST_LITERAL}"; \
	  if test -n "$${RECOVERY_APPROVAL_LITERAL}"; then set -- "$$@" "--approve=$${RECOVERY_APPROVAL_LITERAL}"; fi; \
	  exec python3 scripts/recovery.py "$$@"
else ifneq ($(filter device-lifecycle,$(MAKECMDGOALS)),)
ifneq ($(MAKECMDGOALS),device-lifecycle)
$(error device lifecycle requires exactly one make goal)
endif
override DEVICE_COMMAND_LITERAL := $(value ACTION)
override DEVICE_MANIFEST_LITERAL := $(value DEVICE_MANIFEST)
override DEVICE_APPROVAL_LITERAL := $(value DEVICE_APPROVAL)
export DEVICE_COMMAND_LITERAL DEVICE_MANIFEST_LITERAL DEVICE_APPROVAL_LITERAL
unexport ACTION DEVICE_MANIFEST DEVICE_APPROVAL MAKEFLAGS MFLAGS
MAKEOVERRIDES :=
.PHONY: device-lifecycle
device-lifecycle:
	@set -eu; \
	  case "$${DEVICE_COMMAND_LITERAL}" in plan|prepare|run|resume|status) ;; *) echo 'ACTION=plan|prepare|run|resume|status required' >&2; exit 2 ;; esac; \
	  test -n "$${DEVICE_MANIFEST_LITERAL}" || { echo 'DEVICE_MANIFEST required' >&2; exit 2; }; \
	  set -- "$${DEVICE_COMMAND_LITERAL}" "--manifest=$${DEVICE_MANIFEST_LITERAL}"; \
	  if test -n "$${DEVICE_APPROVAL_LITERAL}"; then set -- "$$@" "--approve=$${DEVICE_APPROVAL_LITERAL}"; fi; \
	  exec python3 scripts/device-lifecycle.py "$$@"
else ifneq ($(filter device-migration,$(MAKECMDGOALS)),)
ifneq ($(MAKECMDGOALS),device-migration)
$(error device migration requires exactly one make goal)
endif
override MIGRATION_ACTION_LITERAL := $(value ACTION)
override MIGRATION_PLAN_LITERAL := $(value DEVICE_MIGRATION_PLAN)
override MIGRATION_APPROVAL_LITERAL := $(value DEVICE_MIGRATION_APPROVAL)
override MIGRATION_RECEIPT_LITERAL := $(value MIGRATION_RECEIPT)
override MIGRATION_CLIENT_LITERAL := $(value MIGRATION_CLIENT)
override MIGRATION_REASON_LITERAL := $(value MIGRATION_REASON)
export MIGRATION_ACTION_LITERAL MIGRATION_PLAN_LITERAL MIGRATION_APPROVAL_LITERAL
export MIGRATION_RECEIPT_LITERAL MIGRATION_CLIENT_LITERAL MIGRATION_REASON_LITERAL
unexport ACTION DEVICE_MIGRATION_PLAN DEVICE_MIGRATION_APPROVAL MIGRATION_RECEIPT MIGRATION_CLIENT MIGRATION_REASON MAKEFLAGS MFLAGS
MAKEOVERRIDES :=
.PHONY: device-migration
device-migration:
	@set -eu; \
	  case "$${MIGRATION_ACTION_LITERAL}" in plan|prepare|publish|status|receipt|attest|ready|rollback) ;; *) echo 'ACTION=plan|prepare|publish|status|receipt|attest|ready|rollback required' >&2; exit 2 ;; esac; \
	  test -n "$${MIGRATION_PLAN_LITERAL}" || { echo 'DEVICE_MIGRATION_PLAN required' >&2; exit 2; }; \
	  set -- "$${MIGRATION_ACTION_LITERAL}" "--plan=$${MIGRATION_PLAN_LITERAL}"; \
	  if test -n "$${MIGRATION_APPROVAL_LITERAL}"; then set -- "$$@" "--approve=$${MIGRATION_APPROVAL_LITERAL}"; fi; \
	  if test -n "$${MIGRATION_RECEIPT_LITERAL}"; then set -- "$$@" "--receipt=$${MIGRATION_RECEIPT_LITERAL}"; fi; \
	  if test -n "$${MIGRATION_CLIENT_LITERAL}"; then set -- "$$@" "--client=$${MIGRATION_CLIENT_LITERAL}"; fi; \
	  if test -n "$${MIGRATION_REASON_LITERAL}"; then set -- "$$@" "--reason=$${MIGRATION_REASON_LITERAL}"; fi; \
	  exec python3 scripts/device-migration.py "$$@"
else ifneq ($(filter probe-payload-throttle,$(MAKECMDGOALS)),)
ifneq ($(MAKECMDGOALS),probe-payload-throttle)
$(error payload probe requires exactly one make goal)
endif
override PAYLOAD_HOST_LITERAL := $(value HOST)
override PAYLOAD_PORT_LITERAL := $(value PORT)
override PAYLOAD_SIZES_LITERAL := $(value SIZES)
override PAYLOAD_ASN_LITERAL := $(value ASN)
override PAYLOAD_SOCKS_PORT_LITERAL := $(value SOCKS_PORT)
override PAYLOAD_UPLOAD_LITERAL := $(value UPLOAD)
override PAYLOAD_CA_FILE_LITERAL := $(value CA_FILE)
override PAYLOAD_SCHEME_LITERAL := $(value SCHEME)
override PAYLOAD_ECHO_PATH_LITERAL := $(value ECHO_PATH)
override PAYLOAD_TIMEOUT_LITERAL := $(value TIMEOUT)
override PAYLOAD_NO_STATE_LITERAL := $(value NO_STATE)
override PAYLOAD_CONNECTION_LITERAL := $(value CONNECTION)
override PAYLOAD_STREAM_TOTAL_LITERAL := $(value STREAM_TOTAL)
override PAYLOAD_STREAM_CHUNK_LITERAL := $(value STREAM_CHUNK)
override PAYLOAD_UPLOAD_SIZES_LITERAL := $(value UPLOAD_SIZES)
override PAYLOAD_IDLE_LITERAL := $(value IDLE)
export PAYLOAD_HOST_LITERAL PAYLOAD_PORT_LITERAL PAYLOAD_SIZES_LITERAL PAYLOAD_ASN_LITERAL PAYLOAD_SOCKS_PORT_LITERAL PAYLOAD_UPLOAD_LITERAL PAYLOAD_CA_FILE_LITERAL PAYLOAD_SCHEME_LITERAL PAYLOAD_ECHO_PATH_LITERAL PAYLOAD_TIMEOUT_LITERAL PAYLOAD_NO_STATE_LITERAL PAYLOAD_CONNECTION_LITERAL PAYLOAD_STREAM_TOTAL_LITERAL PAYLOAD_STREAM_CHUNK_LITERAL PAYLOAD_UPLOAD_SIZES_LITERAL PAYLOAD_IDLE_LITERAL
unexport HOST PORT SIZES ASN SOCKS_PORT UPLOAD CA_FILE SCHEME ECHO_PATH TIMEOUT NO_STATE CONNECTION STREAM_TOTAL STREAM_CHUNK UPLOAD_SIZES IDLE MAKEFLAGS MFLAGS
MAKEOVERRIDES :=
.PHONY: probe-payload-throttle
probe-payload-throttle:
	@set -eu; \
	  test -n "$${PAYLOAD_HOST_LITERAL}" || { echo "HOST is required" >&2; exit 2; }; \
	  set -- --host "$${PAYLOAD_HOST_LITERAL}"; \
	  if test -n "$${PAYLOAD_PORT_LITERAL}"; then set -- "$$@" --port "$${PAYLOAD_PORT_LITERAL}"; fi; \
	  if test -n "$${PAYLOAD_SIZES_LITERAL}"; then set -- "$$@" --sizes "$${PAYLOAD_SIZES_LITERAL}"; fi; \
	  if test -n "$${PAYLOAD_ASN_LITERAL}"; then set -- "$$@" --asn "$${PAYLOAD_ASN_LITERAL}"; fi; \
	  if test -n "$${PAYLOAD_SOCKS_PORT_LITERAL}"; then set -- "$$@" --socks-port "$${PAYLOAD_SOCKS_PORT_LITERAL}"; fi; \
	  case "$${PAYLOAD_UPLOAD_LITERAL:-0}" in 1) set -- "$$@" --upload ;; 0) ;; *) echo "UPLOAD must be 0 or 1" >&2; exit 2 ;; esac; \
	  if test -n "$${PAYLOAD_CA_FILE_LITERAL}"; then set -- "$$@" --ca-file "$${PAYLOAD_CA_FILE_LITERAL}"; fi; \
	  if test -n "$${PAYLOAD_SCHEME_LITERAL}"; then set -- "$$@" --scheme "$${PAYLOAD_SCHEME_LITERAL}"; fi; \
	  if test -n "$${PAYLOAD_ECHO_PATH_LITERAL}"; then set -- "$$@" --echo-path "$${PAYLOAD_ECHO_PATH_LITERAL}"; fi; \
	  if test -n "$${PAYLOAD_TIMEOUT_LITERAL}"; then set -- "$$@" --timeout "$${PAYLOAD_TIMEOUT_LITERAL}"; fi; \
	  case "$${PAYLOAD_NO_STATE_LITERAL:-0}" in 1) set -- "$$@" --no-state ;; 0) ;; *) echo "NO_STATE must be 0 or 1" >&2; exit 2 ;; esac; \
	  case "$${PAYLOAD_CONNECTION_LITERAL:-0}" in 1) set -- "$$@" --connection-checks ;; 0) ;; *) echo "CONNECTION must be 0 or 1" >&2; exit 2 ;; esac; \
	  if test -n "$${PAYLOAD_STREAM_TOTAL_LITERAL}"; then set -- "$$@" --stream-total "$${PAYLOAD_STREAM_TOTAL_LITERAL}"; fi; \
	  if test -n "$${PAYLOAD_STREAM_CHUNK_LITERAL}"; then set -- "$$@" --stream-chunk "$${PAYLOAD_STREAM_CHUNK_LITERAL}"; fi; \
	  if test -n "$${PAYLOAD_UPLOAD_SIZES_LITERAL}"; then set -- "$$@" --upload-sizes "$${PAYLOAD_UPLOAD_SIZES_LITERAL}"; fi; \
	  if test -n "$${PAYLOAD_IDLE_LITERAL}"; then set -- "$$@" --idle "$${PAYLOAD_IDLE_LITERAL}"; fi; \
	  exec ./scripts/probe-payload-throttle.sh "$$@"
else ifneq ($(filter setup-yubikey,$(MAKECMDGOALS)),)
ifneq ($(MAKECMDGOALS),setup-yubikey)
$(error hardware enrollment requires exactly one make goal)
endif
override YUBIKEY_SERIAL_LITERAL := $(value YUBIKEY_SERIAL)
override YUBIKEY_SLOT_LITERAL := $(value YUBIKEY_SLOT)
override YUBIKEY_GENERATE_LITERAL := $(value YUBIKEY_GENERATE)
override YUBIKEY_REENCRYPT_LITERAL := $(value REENCRYPT)
export YUBIKEY_SERIAL_LITERAL YUBIKEY_SLOT_LITERAL YUBIKEY_GENERATE_LITERAL YUBIKEY_REENCRYPT_LITERAL
unexport YUBIKEY_SERIAL YUBIKEY_SLOT YUBIKEY_GENERATE REENCRYPT MAKEFLAGS MFLAGS
MAKEOVERRIDES :=
.PHONY: setup-yubikey
setup-yubikey:
	@set -eu; \
	  case "$${YUBIKEY_SERIAL_LITERAL}:$${YUBIKEY_SLOT_LITERAL}" in *[!0-9:]*|:*|*:) echo 'numeric YUBIKEY_SERIAL and YUBIKEY_SLOT are required' >&2; exit 2 ;; esac; \
	  set -- --serial "$${YUBIKEY_SERIAL_LITERAL}" --slot "$${YUBIKEY_SLOT_LITERAL}"; \
	  case "$${YUBIKEY_GENERATE_LITERAL:-0}" in 1) set -- "$$@" --generate ;; 0) ;; *) echo 'YUBIKEY_GENERATE must be 0 or 1' >&2; exit 2 ;; esac; \
	  case "$${YUBIKEY_REENCRYPT_LITERAL:-0}" in 1|yes|true) set -- "$$@" --reencrypt ;; 0) ;; *) echo 'REENCRYPT must be 0 or 1' >&2; exit 2 ;; esac; \
	  exec ./scripts/setup-yubikey-age.sh "$$@"
else ifneq ($(filter emit-xray,$(MAKECMDGOALS)),)
ifneq ($(MAKECMDGOALS),emit-xray)
$(error native Xray emission requires exactly one make goal)
endif
override XHTTP_CLIENT_LITERAL := $(value CLIENT)
override XHTTP_HOSTS_LITERAL := $(value HOSTS)
override XHTTP_COHORTS_LITERAL := $(value COHORTS)
override XHTTP_SOPS_LITERAL := $(value SOPS_FILE)
override XHTTP_SOPS_FILES_LITERAL := $(value SOPS_FILES)
override XHTTP_SECRETS_LITERAL := $(value SECRETS_FILE)
override XHTTP_PROVIDER_LITERAL := $(value PROVIDER)
override XHTTP_ENV_LITERAL := $(value ENV)
export XHTTP_CLIENT_LITERAL XHTTP_HOSTS_LITERAL XHTTP_COHORTS_LITERAL XHTTP_SOPS_LITERAL XHTTP_SOPS_FILES_LITERAL XHTTP_SECRETS_LITERAL XHTTP_PROVIDER_LITERAL XHTTP_ENV_LITERAL
unexport CLIENT HOSTS COHORTS SOPS_FILE SOPS_FILES SECRETS_FILE PROVIDER ENV MAKEFLAGS MFLAGS
MAKEOVERRIDES :=
.PHONY: emit-xray
emit-xray:
	@test -n "$${XHTTP_CLIENT_LITERAL:-}" || { echo "CLIENT=<name> required"; exit 1; }
	@set -eu; \
	  if test -n "$${XHTTP_SECRETS_LITERAL}"; then export VPN_SECRETS_FILE="$${XHTTP_SECRETS_LITERAL}"; fi; \
	  HOSTS="$${XHTTP_HOSTS_LITERAL}" COHORTS="$${XHTTP_COHORTS_LITERAL}" \
	  SOPS_FILE="$${XHTTP_SOPS_LITERAL}" SOPS_FILES="$${XHTTP_SOPS_FILES_LITERAL}" \
	  PROVIDER="$${XHTTP_PROVIDER_LITERAL:-upcloud}" ENV="$${XHTTP_ENV_LITERAL:-prod}" \
	  ./scripts/emit-singbox.sh "$${XHTTP_CLIENT_LITERAL}" --profile-format xray
else ifneq ($(filter issue-hysteria-ech,$(MAKECMDGOALS)),)
ifneq ($(words $(MAKECMDGOALS)),1)
$(error ECH issuance requires exactly one make goal)
endif
override HYSTERIA_ECH_SOPS_LITERAL := $(value SOPS_FILE)
override HYSTERIA_ECH_BINARY_LITERAL := $(value HYSTERIA_BINARY)
override HYSTERIA_ECH_PUBLIC_LITERAL := $(value HYSTERIA_ECH_PUBLIC_NAME)
override HYSTERIA_ECH_INNER_LITERAL := $(value HYSTERIA_ECH_INNER_NAME)
export HYSTERIA_ECH_SOPS_LITERAL HYSTERIA_ECH_BINARY_LITERAL HYSTERIA_ECH_PUBLIC_LITERAL HYSTERIA_ECH_INNER_LITERAL
unexport SOPS_FILE HYSTERIA_BINARY HYSTERIA_ECH_PUBLIC_NAME HYSTERIA_ECH_INNER_NAME MAKEFLAGS MFLAGS
MAKEOVERRIDES :=
.PHONY: issue-hysteria-ech
issue-hysteria-ech:
	@SOPS_FILE="$${HYSTERIA_ECH_SOPS_LITERAL}" HYSTERIA_BINARY="$${HYSTERIA_ECH_BINARY_LITERAL}" \
	  HYSTERIA_ECH_PUBLIC_NAME="$${HYSTERIA_ECH_PUBLIC_LITERAL}" HYSTERIA_ECH_INNER_NAME="$${HYSTERIA_ECH_INNER_LITERAL}" \
	  python3 scripts/hysteria_ech.py
else ifneq ($(filter awg-issue awg-revoke,$(MAKECMDGOALS)),)
ifneq ($(words $(MAKECMDGOALS)),1)
$(error AWG device operations require exactly one make goal)
endif
PROVIDER ?= upcloud
ENV ?= prod
override AWG_CLIENT_LITERAL := $(value CLIENT)
override AWG_SOPS_FILE_LITERAL := $(value SOPS_FILE)
override AWG_PROVIDER_LITERAL := $(value PROVIDER)
override AWG_ENV_LITERAL := $(value ENV)
override AWG_INSTANCE_LITERAL := $(value AWG_INSTANCE)
override AWG_COHORT_LITERAL := $(value COHORT)
export AWG_CLIENT_LITERAL AWG_SOPS_FILE_LITERAL AWG_PROVIDER_LITERAL AWG_ENV_LITERAL AWG_INSTANCE_LITERAL AWG_COHORT_LITERAL
unexport CLIENT SOPS_FILE PROVIDER ENV AWG_INSTANCE COHORT MAKEFLAGS MFLAGS
MAKEOVERRIDES :=
.PHONY: awg-issue awg-revoke
awg-issue awg-revoke:
	@test -n "$${AWG_CLIENT_LITERAL:-}" && test -n "$${AWG_SOPS_FILE_LITERAL:-}" && test -n "$${AWG_INSTANCE_LITERAL:-}" || { echo "CLIENT, SOPS_FILE and AWG_INSTANCE are required" >&2; exit 1; }
	@python3 scripts/awg_client.py $(if $(filter awg-issue,$(MAKECMDGOALS)),enroll,revoke) \
	  --file "$${AWG_SOPS_FILE_LITERAL}" --host "$${AWG_PROVIDER_LITERAL}:$${AWG_ENV_LITERAL}" \
	  --instance "$${AWG_INSTANCE_LITERAL}" --cohort "$${AWG_COHORT_LITERAL}" -- "$${AWG_CLIENT_LITERAL}"
	@./scripts/audit-log.sh append-best-effort --action "$(MAKECMDGOALS)" --client "$${AWG_CLIENT_LITERAL}" \
	  --provider "$${AWG_PROVIDER_LITERAL}" --env "$${AWG_ENV_LITERAL}" --note "instance=$${AWG_INSTANCE_LITERAL}" >&2
else ifneq ($(filter prepare-disposable-promotion-intent,$(MAKECMDGOALS)),)
ifneq ($(MAKECMDGOALS),prepare-disposable-promotion-intent)
$(error promotion intent preparation requires exactly one make goal)
endif
ifneq ($(strip $(foreach variable,$(.VARIABLES),$(if $(filter command line override,$(origin $(variable))),$(variable)))),)
$(error promotion intent preparation accepts environment inputs only)
endif
override PROMOTION_LIVENESS_CONFIG_LITERAL := $(value PROMOTION_LIVENESS_CONFIG)
override PROMOTION_CLIENT_LITERAL := $(value PROMOTION_CLIENT)
override PROMOTION_COHORT_LITERAL := $(value PROMOTION_COHORT)
override PROMOTION_SOPS_FILE_LITERAL := $(value PROMOTION_SOPS_FILE)
override PROMOTION_AGE_KEY_FILE_LITERAL := $(value PROMOTION_AGE_KEY_FILE)
override PROMOTION_AWG_KEY_FILE_LITERAL := $(value PROMOTION_AWG_KEY_FILE)
override PROMOTION_EXECUTOR_MANIFEST_LITERAL := $(value PROMOTION_EXECUTOR_MANIFEST)
override PROMOTION_CLEANUP_MANIFEST_LITERAL := $(value PROMOTION_CLEANUP_MANIFEST)
override PROMOTION_OUTPUT_DIR_LITERAL := $(value PROMOTION_OUTPUT_DIR)
export PROMOTION_LIVENESS_CONFIG_LITERAL PROMOTION_CLIENT_LITERAL PROMOTION_COHORT_LITERAL PROMOTION_SOPS_FILE_LITERAL
export PROMOTION_AGE_KEY_FILE_LITERAL PROMOTION_AWG_KEY_FILE_LITERAL PROMOTION_EXECUTOR_MANIFEST_LITERAL
export PROMOTION_CLEANUP_MANIFEST_LITERAL PROMOTION_OUTPUT_DIR_LITERAL
unexport PROMOTION_LIVENESS_CONFIG PROMOTION_CLIENT PROMOTION_COHORT PROMOTION_SOPS_FILE PROMOTION_AGE_KEY_FILE
unexport PROMOTION_AWG_KEY_FILE PROMOTION_EXECUTOR_MANIFEST PROMOTION_CLEANUP_MANIFEST PROMOTION_OUTPUT_DIR
unexport MAKEFLAGS MFLAGS
.PHONY: prepare-disposable-promotion-intent
prepare-disposable-promotion-intent:
	@python3 scripts/prepare-disposable-promotion-intent.py
else
PROVIDER ?= upcloud
# deploy-canary deploys ENV=canary, so its default secrets and SOPS paths must name canary files too.
ifneq ($(filter deploy-canary,$(MAKECMDGOALS)),)
ENV      ?= canary
endif
ENV      ?= prod

ifneq ($(filter bootstrap-secrets,$(MAKECMDGOALS)),)
override BOOTSTRAP_XHTTP_PORT_LITERAL := $(value XHTTP_PORT)
override XHTTP_PORT := $(value XHTTP_PORT)
export BOOTSTRAP_XHTTP_PORT_LITERAL
unexport XHTTP_PORT
endif

ifneq ($(filter naive-issue naive-revoke naive-readout,$(MAKECMDGOALS)),)
ifneq ($(words $(MAKECMDGOALS)),1)
$(error Naive device operations require exactly one make goal)
endif
override NAIVE_CLIENT_LITERAL := $(value CLIENT)
override NAIVE_SOPS_FILE_LITERAL := $(value SOPS_FILE)
override NAIVE_OUTPUT_LITERAL := $(value OUTPUT)
override CLIENT := $(value CLIENT)
override SOPS_FILE := $(value SOPS_FILE)
override OUTPUT := $(value OUTPUT)
export NAIVE_CLIENT_LITERAL NAIVE_SOPS_FILE_LITERAL NAIVE_OUTPUT_LITERAL
unexport CLIENT SOPS_FILE OUTPUT MAKEFLAGS MFLAGS
MAKEOVERRIDES :=
endif

ifneq ($(filter observability-pki-prepare,$(MAKECMDGOALS)),)
ifneq ($(words $(MAKECMDGOALS)),1)
$(error observability PKI preparation requires exactly one make goal)
endif
_OBSERVABILITY_PKI_ALLOWED := OBSERVABILITY_PKI_CONFIG OBSERVABILITY_PKI_OUTPUT
_OBSERVABILITY_PKI_COMMAND := $(foreach variable,$(.VARIABLES),$(if $(filter command line override,$(origin $(variable))),$(variable)))
ifneq ($(strip $(filter-out $(_OBSERVABILITY_PKI_ALLOWED),$(_OBSERVABILITY_PKI_COMMAND))),)
$(error observability PKI preparation accepts only private configuration and output paths)
endif
override OBSERVABILITY_PKI_CONFIG_LITERAL := $(value OBSERVABILITY_PKI_CONFIG)
override OBSERVABILITY_PKI_OUTPUT_LITERAL := $(value OBSERVABILITY_PKI_OUTPUT)
export OBSERVABILITY_PKI_CONFIG_LITERAL OBSERVABILITY_PKI_OUTPUT_LITERAL
unexport OBSERVABILITY_PKI_CONFIG OBSERVABILITY_PKI_OUTPUT MAKEFLAGS MFLAGS
MAKEOVERRIDES :=
endif

# The staging acceptance coordinator accepts only three private absolute paths.
# Capture command-line values literally before any included make logic can
# expand them, and expose no generic action or environment selector.
ifneq ($(filter observability-staging-acceptance,$(MAKECMDGOALS)),)
ifneq ($(words $(MAKECMDGOALS)),1)
$(error observability staging acceptance requires exactly one make goal)
endif

_OBSERVABILITY_STAGING_ACCEPTANCE_ALLOWED := OBSERVABILITY_STAGING_ACCEPTANCE_MANIFEST OBSERVABILITY_STAGING_ACCEPTANCE_JOURNAL OBSERVABILITY_STAGING_ACCEPTANCE_RECEIPTS
_OBSERVABILITY_STAGING_ACCEPTANCE_COMMAND := $(foreach variable,$(.VARIABLES),$(if $(filter command line override,$(origin $(variable))),$(variable)))
ifneq ($(strip $(filter-out $(_OBSERVABILITY_STAGING_ACCEPTANCE_ALLOWED),$(_OBSERVABILITY_STAGING_ACCEPTANCE_COMMAND))),)
$(error observability staging acceptance accepts only manifest, journal, and receipts paths)
endif
override OBSERVABILITY_STAGING_ACCEPTANCE_MANIFEST_LITERAL := $(value OBSERVABILITY_STAGING_ACCEPTANCE_MANIFEST)
override OBSERVABILITY_STAGING_ACCEPTANCE_JOURNAL_LITERAL := $(value OBSERVABILITY_STAGING_ACCEPTANCE_JOURNAL)
override OBSERVABILITY_STAGING_ACCEPTANCE_RECEIPTS_LITERAL := $(value OBSERVABILITY_STAGING_ACCEPTANCE_RECEIPTS)
export OBSERVABILITY_STAGING_ACCEPTANCE_MANIFEST_LITERAL
export OBSERVABILITY_STAGING_ACCEPTANCE_JOURNAL_LITERAL
export OBSERVABILITY_STAGING_ACCEPTANCE_RECEIPTS_LITERAL
unexport OBSERVABILITY_STAGING_ACCEPTANCE_MANIFEST OBSERVABILITY_STAGING_ACCEPTANCE_JOURNAL OBSERVABILITY_STAGING_ACCEPTANCE_RECEIPTS
unexport MAKEFLAGS MFLAGS
MAKEOVERRIDES :=
endif

_OBSERVABILITY_STAGING_PREPARATION_GOALS := observability-staging-prepare observability-staging-materialize
ifneq ($(filter $(_OBSERVABILITY_STAGING_PREPARATION_GOALS),$(MAKECMDGOALS)),)
ifneq ($(words $(MAKECMDGOALS)),1)
$(error observability staging input preparation requires exactly one make goal)
endif
ifeq ($(filter observability-staging-prepare,$(MAKECMDGOALS)),observability-staging-prepare)
_OBSERVABILITY_STAGING_PREPARATION_ALLOWED := OBSERVABILITY_STAGING_ROOT OBSERVABILITY_STAGING_CONFIG OBSERVABILITY_STAGING_TELEGRAM_INPUT
else
_OBSERVABILITY_STAGING_PREPARATION_ALLOWED := OBSERVABILITY_STAGING_ROOT
endif
_OBSERVABILITY_STAGING_PREPARATION_COMMAND := $(foreach variable,$(.VARIABLES),$(if $(filter command line override,$(origin $(variable))),$(variable)))
ifneq ($(strip $(filter-out $(_OBSERVABILITY_STAGING_PREPARATION_ALLOWED),$(_OBSERVABILITY_STAGING_PREPARATION_COMMAND))),)
$(error observability staging input preparation accepts only the required private paths)
endif
override OBSERVABILITY_STAGING_ROOT_LITERAL := $(value OBSERVABILITY_STAGING_ROOT)
override OBSERVABILITY_STAGING_CONFIG_LITERAL := $(value OBSERVABILITY_STAGING_CONFIG)
override OBSERVABILITY_STAGING_TELEGRAM_INPUT_LITERAL := $(value OBSERVABILITY_STAGING_TELEGRAM_INPUT)
export OBSERVABILITY_STAGING_ROOT_LITERAL OBSERVABILITY_STAGING_CONFIG_LITERAL
export OBSERVABILITY_STAGING_TELEGRAM_INPUT_LITERAL
unexport OBSERVABILITY_STAGING_ROOT OBSERVABILITY_STAGING_CONFIG OBSERVABILITY_STAGING_TELEGRAM_INPUT
unexport MAKEFLAGS MFLAGS
MAKEOVERRIDES :=
endif

_OBSERVABILITY_STAGING_CLEANUP_GOALS := observability-staging-cleanup-preflight observability-staging-cleanup-snapshot observability-staging-cleanup-seal observability-staging-cleanup-validate observability-staging-cleanup
ifneq ($(filter $(_OBSERVABILITY_STAGING_CLEANUP_GOALS),$(MAKECMDGOALS)),)
ifneq ($(words $(MAKECMDGOALS)),1)
$(error observability staging cleanup requires exactly one make goal)
endif
_OBSERVABILITY_STAGING_CLEANUP_CREDENTIALS := UPCLOUD_TOKEN UPCLOUD_USERNAME UPCLOUD_PASSWORD UPCLOUD_API_USERNAME UPCLOUD_API_PASSWORD HCLOUD_TOKEN SCW_ACCESS_KEY SCW_SECRET_KEY SCW_DEFAULT_PROJECT_ID SCW_DEFAULT_ORGANIZATION_ID
ifneq ($(strip $(foreach variable,$(_OBSERVABILITY_STAGING_CLEANUP_CREDENTIALS),$(if $(filter-out undefined environment,$(origin $(variable))),$(variable)))),)
$(error observability staging cleanup credentials must come from the environment)
endif
_OBSERVABILITY_STAGING_CLEANUP_ALLOWED := OBSERVABILITY_STAGING_CLEANUP_JOURNAL OBSERVABILITY_STAGING_CLEANUP_SNAPSHOT OBSERVABILITY_STAGING_CLEANUP_APPROVAL OBSERVABILITY_STAGING_CLEANUP_MANIFEST OBSERVABILITY_STAGING_CLEANUP_RECEIPT
_OBSERVABILITY_STAGING_CLEANUP_COMMAND := $(foreach variable,$(.VARIABLES),$(if $(filter command line override,$(origin $(variable))),$(variable)))
ifneq ($(strip $(filter-out $(_OBSERVABILITY_STAGING_CLEANUP_ALLOWED),$(_OBSERVABILITY_STAGING_CLEANUP_COMMAND))),)
$(error observability staging cleanup accepts only private artifact paths)
endif
override OBSERVABILITY_STAGING_CLEANUP_JOURNAL_LITERAL := $(value OBSERVABILITY_STAGING_CLEANUP_JOURNAL)
override OBSERVABILITY_STAGING_CLEANUP_SNAPSHOT_LITERAL := $(value OBSERVABILITY_STAGING_CLEANUP_SNAPSHOT)
override OBSERVABILITY_STAGING_CLEANUP_APPROVAL_LITERAL := $(value OBSERVABILITY_STAGING_CLEANUP_APPROVAL)
override OBSERVABILITY_STAGING_CLEANUP_MANIFEST_LITERAL := $(value OBSERVABILITY_STAGING_CLEANUP_MANIFEST)
override OBSERVABILITY_STAGING_CLEANUP_RECEIPT_LITERAL := $(value OBSERVABILITY_STAGING_CLEANUP_RECEIPT)
export OBSERVABILITY_STAGING_CLEANUP_JOURNAL_LITERAL OBSERVABILITY_STAGING_CLEANUP_SNAPSHOT_LITERAL
export OBSERVABILITY_STAGING_CLEANUP_APPROVAL_LITERAL OBSERVABILITY_STAGING_CLEANUP_MANIFEST_LITERAL
export OBSERVABILITY_STAGING_CLEANUP_RECEIPT_LITERAL
unexport OBSERVABILITY_STAGING_CLEANUP_JOURNAL OBSERVABILITY_STAGING_CLEANUP_SNAPSHOT
unexport OBSERVABILITY_STAGING_CLEANUP_APPROVAL OBSERVABILITY_STAGING_CLEANUP_MANIFEST
unexport OBSERVABILITY_STAGING_CLEANUP_RECEIPT MAKEFLAGS MFLAGS
MAKEOVERRIDES :=
endif

ifneq ($(filter render-console-bootstrap,$(MAKECMDGOALS)),)
ifneq ($(words $(MAKECMDGOALS)),1)
$(error Console bootstrap rendering requires exactly one Make goal)
endif
_CONSOLE_RENDER_ALLOWED := CONSOLE_BOOTSTRAP_CONFIG
_CONSOLE_RENDER_COMMAND := $(foreach variable,$(.VARIABLES),$(if $(filter command line override,$(origin $(variable))),$(variable)))
ifneq ($(strip $(filter-out $(_CONSOLE_RENDER_ALLOWED),$(_CONSOLE_RENDER_COMMAND))),)
$(error Console rendering accepts only CONSOLE_BOOTSTRAP_CONFIG)
endif
override CONSOLE_BOOTSTRAP_CONFIG := $(value CONSOLE_BOOTSTRAP_CONFIG)
export CONSOLE_BOOTSTRAP_CONFIG
unexport MAKEFLAGS MFLAGS TAILSCALE_AUTH_KEY
MAKEOVERRIDES :=
endif

# Bootstrap accepts a literal one-node selector and private configuration.
# Reject capability assignments before Make can expand exported expressions.
ifneq ($(filter bootstrap-tailnet inspect-tailnet-bootstrap,$(MAKECMDGOALS)),)
ifneq ($(words $(MAKECMDGOALS)),1)
$(error Tailnet bootstrap requires exactly one Make goal)
endif
_TAILNET_BOOTSTRAP_ALLOWED := ANSIBLE_LIMIT TAILNET_BOOTSTRAP_CONFIG
_TAILNET_BOOTSTRAP_COMMAND := $(foreach variable,$(.VARIABLES),$(if $(filter command line override,$(origin $(variable))),$(variable)))
ifneq ($(strip $(filter-out $(_TAILNET_BOOTSTRAP_ALLOWED),$(_TAILNET_BOOTSTRAP_COMMAND))),)
$(error Tailnet bootstrap accepts only ANSIBLE_LIMIT and TAILNET_BOOTSTRAP_CONFIG command-line fields)
endif
ifneq ($(filter-out undefined environment,$(origin TAILSCALE_AUTH_KEY)),)
$(error Tailnet bootstrap credentials must come from the environment)
endif
override BOOTSTRAP_TARGET := $(value ANSIBLE_LIMIT)
override TAILNET_BOOTSTRAP_CONFIG := $(value TAILNET_BOOTSTRAP_CONFIG)
_TAILNET_BOOTSTRAP_KEY_ORIGIN := $(origin TAILSCALE_AUTH_KEY)
override TAILSCALE_AUTH_KEY := $(value TAILSCALE_AUTH_KEY)
override ENV := $(value ENV)
override PROVIDER := $(value PROVIDER)
override HOME := $(value HOME)
override DEPLOY_SOURCE_REVISION :=
override DEPLOYABLE_SOURCE_DIGEST :=
export BOOTSTRAP_TARGET TAILNET_BOOTSTRAP_CONFIG
ifeq ($(MAKECMDGOALS),inspect-tailnet-bootstrap)
unexport TAILSCALE_AUTH_KEY
else ifeq ($(_TAILNET_BOOTSTRAP_KEY_ORIGIN),environment)
export TAILSCALE_AUTH_KEY
else
unexport TAILSCALE_AUTH_KEY
endif
unexport ANSIBLE_LIMIT MAKEFLAGS MFLAGS
MAKEOVERRIDES :=
endif

# Recovery acceptance has two fixed staging-only operations. Reject caller
# selection of a generic fault and keep the one-use enrollment key ambient.
_TAILNET_RECOVERY_GOALS := staging-tailnet-controller-loss-test staging-tailnet-reboot-recovery-test
ifneq ($(filter $(_TAILNET_RECOVERY_GOALS),$(MAKECMDGOALS)),)
ifneq ($(words $(MAKECMDGOALS)),1)
$(error Tailnet recovery acceptance requires exactly one Make goal)
endif
_TAILNET_RECOVERY_ALLOWED := ANSIBLE_LIMIT TAILNET_RECOVERY_CONFIG
_TAILNET_RECOVERY_COMMAND := $(foreach variable,$(.VARIABLES),$(if $(filter command line override,$(origin $(variable))),$(variable)))
ifneq ($(strip $(filter-out $(_TAILNET_RECOVERY_ALLOWED),$(_TAILNET_RECOVERY_COMMAND))),)
$(error Tailnet recovery acceptance accepts only ANSIBLE_LIMIT and TAILNET_RECOVERY_CONFIG command-line fields)
endif
ifneq ($(filter-out undefined environment,$(origin TAILSCALE_AUTH_KEY)),)
$(error Tailnet recovery acceptance credentials must come from the environment)
endif
override TAILNET_RECOVERY_TARGET := $(value ANSIBLE_LIMIT)
override TAILNET_RECOVERY_CONFIG := $(value TAILNET_RECOVERY_CONFIG)
_TAILNET_RECOVERY_KEY_ORIGIN := $(origin TAILSCALE_AUTH_KEY)
override TAILSCALE_AUTH_KEY := $(value TAILSCALE_AUTH_KEY)
override ENV := $(value ENV)
override PROVIDER := $(value PROVIDER)
override HOME := $(value HOME)
override DEPLOY_SOURCE_REVISION :=
override DEPLOYABLE_SOURCE_DIGEST :=
ifeq ($(filter staging-tailnet-controller-loss-test,$(MAKECMDGOALS)),staging-tailnet-controller-loss-test)
override TAILNET_RECOVERY_SCENARIO := controller-loss
else
override TAILNET_RECOVERY_SCENARIO := reboot
endif
export TAILNET_RECOVERY_TARGET TAILNET_RECOVERY_CONFIG TAILNET_RECOVERY_SCENARIO
ifeq ($(_TAILNET_RECOVERY_KEY_ORIGIN),environment)
export TAILSCALE_AUTH_KEY
else
unexport TAILSCALE_AUTH_KEY
endif
unexport ANSIBLE_LIMIT MAKEFLAGS MFLAGS
MAKEOVERRIDES :=
endif

# This target accepts operator paths and aliases.  Keep them literal before
# included Makefiles, exported variables, or eager source-identity recipes can
# evaluate command-line Make syntax.
ifneq ($(filter network-exposure-review,$(MAKECMDGOALS)),)
ifneq ($(words $(MAKECMDGOALS)),1)
$(error network exposure review requires exactly one Make goal)
endif
_NETWORK_EXPOSURE_ALLOWED_COMMAND_VARIABLES := NETWORK_EXPOSURE_CONFIG ANSIBLE_LIMIT
_NETWORK_EXPOSURE_COMMAND_VARIABLES := $(foreach variable,$(.VARIABLES),$(if $(filter command line override,$(origin $(variable))),$(variable)))
_NETWORK_EXPOSURE_FORBIDDEN_COMMAND_VARIABLES := $(filter-out $(_NETWORK_EXPOSURE_ALLOWED_COMMAND_VARIABLES),$(_NETWORK_EXPOSURE_COMMAND_VARIABLES))
ifneq ($(strip $(_NETWORK_EXPOSURE_FORBIDDEN_COMMAND_VARIABLES)),)
$(error network exposure review accepts command-line values only for NETWORK_EXPOSURE_CONFIG and ANSIBLE_LIMIT)
endif
_NETWORK_EXPOSURE_LITERAL_INPUTS := $(value NETWORK_EXPOSURE_CONFIG)$(value ANSIBLE_LIMIT)$(value ENV)$(value PROVIDER)$(value HOME)$(value DEPLOY_SOURCE_REVISION)$(value DEPLOYABLE_SOURCE_DIGEST)
override NETWORK_EXPOSURE_CONFIG := $(value NETWORK_EXPOSURE_CONFIG)
override ANSIBLE_LIMIT := $(value ANSIBLE_LIMIT)
override ENV := $(value ENV)
override PROVIDER := $(value PROVIDER)
override HOME := $(value HOME)
override DEPLOY_SOURCE_REVISION :=
override DEPLOYABLE_SOURCE_DIGEST :=
MAKEOVERRIDES :=
ifneq ($(findstring $$,$(_NETWORK_EXPOSURE_LITERAL_INPUTS)),)
$(error network exposure review inputs must be literal values)
endif
ifneq ($(findstring ",$(_NETWORK_EXPOSURE_LITERAL_INPUTS)),)
$(error network exposure review inputs must be literal values)
endif
ifneq ($(findstring ',$(_NETWORK_EXPOSURE_LITERAL_INPUTS)),)
$(error network exposure review inputs must be literal values)
endif
endif

# Tailnet promotion accepts one private config path and ambient provider
# capabilities. Capture them before includes and eager assignments can expand
# command-line Make syntax.
ifneq ($(filter tailnet-network-promote,$(MAKECMDGOALS)),)
ifneq ($(words $(MAKECMDGOALS)),1)
$(error Tailnet network promotion requires exactly one Make goal)
endif
_TAILNET_NETWORK_ALLOWED_COMMAND_VARIABLES := TAILNET_NETWORK_CONFIG
_TAILNET_NETWORK_COMMAND_VARIABLES := $(foreach variable,$(.VARIABLES),$(if $(filter command line override,$(origin $(variable))),$(variable)))
_TAILNET_NETWORK_FORBIDDEN_COMMAND_VARIABLES := $(filter-out $(_TAILNET_NETWORK_ALLOWED_COMMAND_VARIABLES),$(_TAILNET_NETWORK_COMMAND_VARIABLES))
ifneq ($(filter-out undefined environment,$(origin UPCLOUD_TOKEN)),)
$(error Tailnet network promotion provider credentials must come from the environment)
endif
ifneq ($(strip $(_TAILNET_NETWORK_FORBIDDEN_COMMAND_VARIABLES)),)
$(error Tailnet network promotion accepts command-line values only for TAILNET_NETWORK_CONFIG)
endif
_TAILNET_NETWORK_LITERAL_INPUTS := $(value ENV)$(value PROVIDER)$(value HOME)$(value DEPLOY_SOURCE_REVISION)$(value DEPLOYABLE_SOURCE_DIGEST)
override TAILNET_NETWORK_CONFIG := $(value TAILNET_NETWORK_CONFIG)
override ENV := $(value ENV)
override PROVIDER := $(value PROVIDER)
override HOME := $(value HOME)
override DEPLOY_SOURCE_REVISION :=
override DEPLOYABLE_SOURCE_DIGEST :=
override UPCLOUD_TOKEN := $(value UPCLOUD_TOKEN)
export TAILNET_NETWORK_CONFIG UPCLOUD_TOKEN
unexport UPCLOUD_USERNAME UPCLOUD_PASSWORD UPCLOUD_API_USERNAME UPCLOUD_API_PASSWORD
unexport MAKEFLAGS MFLAGS
MAKEOVERRIDES :=
ifneq ($(findstring $$,$(_TAILNET_NETWORK_LITERAL_INPUTS)),)
$(error Tailnet network promotion inputs must be literal values)
endif
ifneq ($(findstring ",$(_TAILNET_NETWORK_LITERAL_INPUTS)),)
$(error Tailnet network promotion inputs must be literal values)
endif
ifneq ($(findstring ',$(_TAILNET_NETWORK_LITERAL_INPUTS)),)
$(error Tailnet network promotion inputs must be literal values)
endif
endif

# Disposable liveness lifecycle inputs are controller data, not Make syntax.
# Capture them before trusted includes and eager source-identity assignments.
_DISPOSABLE_LIVENESS_GOALS := prepare-disposable-liveness provision-disposable-liveness-runtime install-disposable-liveness-sentinel protocol-liveness-disposable deonboard-disposable-liveness retire-expired-disposable-liveness
ifneq ($(filter $(_DISPOSABLE_LIVENESS_GOALS),$(MAKECMDGOALS)),)
ifneq ($(words $(MAKECMDGOALS)),1)
$(error disposable liveness requires exactly one Make goal)
endif
ifneq ($(filter prepare-disposable-liveness,$(MAKECMDGOALS)),)
_DISPOSABLE_LIVENESS_ALLOWED_COMMAND_VARIABLES := EXECUTOR_PROFILE EXECUTOR_MANIFEST
else ifneq ($(filter retire-expired-disposable-liveness,$(MAKECMDGOALS)),)
_DISPOSABLE_LIVENESS_ALLOWED_COMMAND_VARIABLES := EXECUTOR_MANIFEST EXECUTOR_RECEIPT
else ifneq ($(filter provision-disposable-liveness-runtime,$(MAKECMDGOALS)),)
_DISPOSABLE_LIVENESS_ALLOWED_COMMAND_VARIABLES := EXECUTOR_MANIFEST RUNTIME_WORK_DIR STAGING_TRUST_ANCHOR
else ifneq ($(filter install-disposable-liveness-sentinel,$(MAKECMDGOALS)),)
_DISPOSABLE_LIVENESS_ALLOWED_COMMAND_VARIABLES := LIVENESS_CONFIG SENTINEL CLIENT EXECUTOR_MANIFEST EXECUTOR_BINDING STAGING_CLEANUP_MANIFEST HOSTS COHORTS
ifneq ($(strip $(value SOPS_FILES)),)
$(error disposable install requires one shared staging secrets file)
endif
else ifneq ($(filter protocol-liveness-disposable,$(MAKECMDGOALS)),)
_DISPOSABLE_LIVENESS_ALLOWED_COMMAND_VARIABLES := LIVENESS_CONFIG EXECUTOR_MANIFEST EXECUTOR_BINDING
else
_DISPOSABLE_LIVENESS_ALLOWED_COMMAND_VARIABLES := EXECUTOR_MANIFEST EXECUTOR_BINDING STAGING_POST_DESTROY_EVIDENCE LIVENESS_SENTINEL_REGISTRY LIVENESS_CONFIG SOPS_FILE DEONBOARD_EVIDENCE BOUND_CLEANUP_MANIFEST REISSUED_CLEANUP_MANIFEST
endif
_DISPOSABLE_LIVENESS_COMMAND_VARIABLES := $(foreach variable,$(.VARIABLES),$(if $(filter command line override,$(origin $(variable))),$(variable)))
_DISPOSABLE_LIVENESS_FORBIDDEN_COMMAND_VARIABLES := $(filter-out $(_DISPOSABLE_LIVENESS_ALLOWED_COMMAND_VARIABLES),$(_DISPOSABLE_LIVENESS_COMMAND_VARIABLES))
ifneq ($(strip $(_DISPOSABLE_LIVENESS_FORBIDDEN_COMMAND_VARIABLES)),)
$(error disposable liveness accepts only its documented command-line fields)
endif
_DISPOSABLE_LIVENESS_LITERAL_INPUTS := $(value EXECUTOR_PROFILE)$(value EXECUTOR_MANIFEST)$(value EXECUTOR_BINDING)$(value STAGING_CLEANUP_MANIFEST)$(value STAGING_POST_DESTROY_EVIDENCE)$(value DEONBOARD_EVIDENCE)$(value LIVENESS_CONFIG)$(value LIVENESS_SENTINEL_REGISTRY)$(value SENTINEL)$(value CLIENT)$(value SOPS_FILE)$(value HOSTS)$(value COHORTS)$(value ENV)$(value PROVIDER)$(value HOME)$(value DEPLOY_SOURCE_REVISION)$(value DEPLOYABLE_SOURCE_DIGEST)$(value RUNTIME_WORK_DIR)$(value STAGING_TRUST_ANCHOR)$(value EXECUTOR_RECEIPT)$(value BOUND_CLEANUP_MANIFEST)$(value REISSUED_CLEANUP_MANIFEST)
override EXECUTOR_PROFILE := $(value EXECUTOR_PROFILE)
override EXECUTOR_RECEIPT := $(value EXECUTOR_RECEIPT)
override EXECUTOR_MANIFEST := $(value EXECUTOR_MANIFEST)
override RUNTIME_WORK_DIR := $(value RUNTIME_WORK_DIR)
override STAGING_TRUST_ANCHOR := $(value STAGING_TRUST_ANCHOR)
override EXECUTOR_BINDING := $(value EXECUTOR_BINDING)
override STAGING_CLEANUP_MANIFEST := $(value STAGING_CLEANUP_MANIFEST)
override STAGING_POST_DESTROY_EVIDENCE := $(value STAGING_POST_DESTROY_EVIDENCE)
override DEONBOARD_EVIDENCE := $(value DEONBOARD_EVIDENCE)
override BOUND_CLEANUP_MANIFEST := $(value BOUND_CLEANUP_MANIFEST)
override REISSUED_CLEANUP_MANIFEST := $(value REISSUED_CLEANUP_MANIFEST)
override LIVENESS_CONFIG := $(value LIVENESS_CONFIG)
override LIVENESS_SENTINEL_REGISTRY := $(value LIVENESS_SENTINEL_REGISTRY)
override SENTINEL := $(value SENTINEL)
override CLIENT := $(value CLIENT)
override SOPS_FILE := $(value SOPS_FILE)
override HOSTS := $(value HOSTS)
override COHORTS := $(value COHORTS)
override ENV := $(value ENV)
override PROVIDER := $(value PROVIDER)
override HOME := $(value HOME)
override DEPLOY_SOURCE_REVISION :=
override DEPLOYABLE_SOURCE_DIGEST :=
MAKEOVERRIDES :=
unexport MAKEFLAGS MFLAGS
ifneq ($(findstring $$,$(_DISPOSABLE_LIVENESS_LITERAL_INPUTS)),)
$(error disposable liveness inputs must be literal values)
endif
ifneq ($(findstring ",$(_DISPOSABLE_LIVENESS_LITERAL_INPUTS)),)
$(error disposable liveness inputs must be literal values)
endif
ifneq ($(findstring ',$(_DISPOSABLE_LIVENESS_LITERAL_INPUTS)),)
$(error disposable liveness inputs must be literal values)
endif
endif

# Unbound staging client retirement mutates one encrypted SOPS document.  Its
# private evidence paths are data, never Make syntax, and provider credentials
# have no place in this provider-read-free recovery operation.
ifneq ($(filter retire-unbound-staging-client retire-unbound-staging-executor,$(MAKECMDGOALS)),)
ifneq ($(words $(MAKECMDGOALS)),1)
$(error unbound staging client retirement requires exactly one Make goal)
endif
_UNBOUND_RETIRE_ALLOWED_COMMAND_VARIABLES := UNBOUND_STAGING_INTENT STAGING_CLEANUP_MANIFEST STAGING_POST_DESTROY_EVIDENCE SOPS_FILE UNBOUND_CLIENT_JOURNAL UNBOUND_CLIENT_RECEIPT
ifeq ($(MAKECMDGOALS),retire-unbound-staging-executor)
_UNBOUND_RETIRE_ALLOWED_COMMAND_VARIABLES += UNBOUND_EXECUTOR_RECEIPT
endif
_UNBOUND_RETIRE_COMMAND_VARIABLES := $(foreach variable,$(.VARIABLES),$(if $(filter command line override,$(origin $(variable))),$(variable)))
_UNBOUND_RETIRE_FORBIDDEN_COMMAND_VARIABLES := $(filter-out $(_UNBOUND_RETIRE_ALLOWED_COMMAND_VARIABLES),$(_UNBOUND_RETIRE_COMMAND_VARIABLES))
ifneq ($(filter-out undefined environment,$(origin SOPS_AGE_KEY_FILE) $(origin SOPS_AGE_KEY_CMD) $(origin UPCLOUD_USERNAME) $(origin UPCLOUD_PASSWORD) $(origin UPCLOUD_API_USERNAME) $(origin UPCLOUD_API_PASSWORD) $(origin UPCLOUD_TOKEN) $(origin VULTR_API_KEY) $(origin TF_VAR_vultr_api_key) $(origin HCLOUD_TOKEN) $(origin SCW_ACCESS_KEY) $(origin SCW_SECRET_KEY) $(origin SCW_DEFAULT_PROJECT_ID) $(origin TAILSCALE_AUTH_KEY)),)
$(error unbound staging client retirement credentials must come from the environment)
endif
ifneq ($(strip $(_UNBOUND_RETIRE_FORBIDDEN_COMMAND_VARIABLES)),)
$(error unbound staging client retirement accepts only its documented command-line fields)
endif
_UNBOUND_RETIRE_LITERAL_INPUTS := $(value UNBOUND_STAGING_INTENT)$(value STAGING_CLEANUP_MANIFEST)$(value STAGING_POST_DESTROY_EVIDENCE)$(value SOPS_FILE)$(value UNBOUND_CLIENT_JOURNAL)$(value UNBOUND_CLIENT_RECEIPT)$(value UNBOUND_EXECUTOR_RECEIPT)$(value ENV)$(value PROVIDER)$(value HOME)$(value DEPLOY_SOURCE_REVISION)$(value DEPLOYABLE_SOURCE_DIGEST)
override UNBOUND_STAGING_INTENT := $(value UNBOUND_STAGING_INTENT)
override STAGING_CLEANUP_MANIFEST := $(value STAGING_CLEANUP_MANIFEST)
override STAGING_POST_DESTROY_EVIDENCE := $(value STAGING_POST_DESTROY_EVIDENCE)
override SOPS_FILE := $(value SOPS_FILE)
override UNBOUND_CLIENT_JOURNAL := $(value UNBOUND_CLIENT_JOURNAL)
override UNBOUND_CLIENT_RECEIPT := $(value UNBOUND_CLIENT_RECEIPT)
override UNBOUND_EXECUTOR_RECEIPT := $(value UNBOUND_EXECUTOR_RECEIPT)
export UNBOUND_STAGING_INTENT STAGING_CLEANUP_MANIFEST STAGING_POST_DESTROY_EVIDENCE SOPS_FILE UNBOUND_CLIENT_JOURNAL UNBOUND_CLIENT_RECEIPT UNBOUND_EXECUTOR_RECEIPT
override ENV := $(value ENV)
override PROVIDER := $(value PROVIDER)
override HOME := $(value HOME)
override DEPLOY_SOURCE_REVISION :=
override DEPLOYABLE_SOURCE_DIGEST :=
MAKEOVERRIDES :=
unexport MAKEFLAGS MFLAGS
unexport UPCLOUD_USERNAME UPCLOUD_PASSWORD UPCLOUD_API_USERNAME UPCLOUD_API_PASSWORD UPCLOUD_TOKEN VULTR_API_KEY TF_VAR_vultr_api_key HCLOUD_TOKEN SCW_ACCESS_KEY SCW_SECRET_KEY SCW_DEFAULT_PROJECT_ID TAILSCALE_AUTH_KEY
ifneq ($(findstring $$,$(_UNBOUND_RETIRE_LITERAL_INPUTS)),)
$(error unbound staging client retirement inputs must be literal values)
endif
ifneq ($(findstring ",$(_UNBOUND_RETIRE_LITERAL_INPUTS)),)
$(error unbound staging client retirement inputs must be literal values)
endif
ifneq ($(findstring ',$(_UNBOUND_RETIRE_LITERAL_INPUTS)),)
$(error unbound staging client retirement inputs must be literal values)
endif
endif

ifneq ($(filter staging-cleanup-manifest staging-cleanup-reissue staging-destroy,$(MAKECMDGOALS)),)
ifneq ($(filter-out undefined environment,$(origin HOME)),)
$(error staging lifecycle home must come from the trusted controller environment)
endif
override HOME := $(value HOME)
endif

-include .fleet.mk

ifneq ($(filter blue-green,$(MAKECMDGOALS)),)
override BLUE_GREEN_ENV_EXPLICIT := $(if $(filter command line environment,$(origin ENV)),1,0)
endif

# Capture deployment labels before the eager Terraform path assignments below.
# The included fleet file remains trusted executable Make configuration.
ifneq ($(filter deploy dry-run deploy-canary blue-green backup-configure install-ssh-recovery staging-cleanup-manifest staging-cleanup-reissue staging-destroy $(_DISPOSABLE_LIVENESS_GOALS),$(MAKECMDGOALS)),)
override ENV := $(value ENV)
override PROVIDER := $(value PROVIDER)
endif

# Staging credentials are ambient capabilities, never Make expressions. Reject
# every non-environment origin before eager assignments or child-environment
# construction can expand attacker-controlled Make syntax.
ifneq ($(filter staging-cleanup-manifest staging-cleanup-reissue staging-destroy,$(MAKECMDGOALS)),)
ifneq ($(words $(MAKECMDGOALS)),1)
$(error staging cleanup requires exactly one Make goal)
endif
ifneq ($(filter-out undefined environment,$(origin UPCLOUD_USERNAME) $(origin UPCLOUD_PASSWORD) $(origin UPCLOUD_API_USERNAME) $(origin UPCLOUD_API_PASSWORD) $(origin UPCLOUD_TOKEN) $(origin VULTR_API_KEY) $(origin TF_VAR_vultr_api_key)),)
$(error staging cleanup credentials must come from the environment)
endif
ifeq ($(value PROVIDER),vultr)
ifeq ($(origin VULTR_API_KEY),undefined)
$(error Vultr staging cleanup requires VULTR_API_KEY from the environment)
endif
override VULTR_API_KEY := $(value VULTR_API_KEY)
export VULTR_API_KEY
unexport UPCLOUD_USERNAME UPCLOUD_PASSWORD UPCLOUD_API_USERNAME UPCLOUD_API_PASSWORD UPCLOUD_TOKEN
else
_STAGING_PRIMARY_CREDENTIALS := $(if $(value UPCLOUD_USERNAME),1,0)$(if $(value UPCLOUD_PASSWORD),1,0)
_STAGING_ALIAS_CREDENTIALS := $(if $(value UPCLOUD_API_USERNAME),1,0)$(if $(value UPCLOUD_API_PASSWORD),1,0)
_STAGING_TOKEN_CREDENTIAL := $(if $(value UPCLOUD_TOKEN),1,0)
ifeq ($(_STAGING_PRIMARY_CREDENTIALS)$(_STAGING_ALIAS_CREDENTIALS)$(_STAGING_TOKEN_CREDENTIAL),11000)
override UPCLOUD_USERNAME := $(value UPCLOUD_USERNAME)
override UPCLOUD_PASSWORD := $(value UPCLOUD_PASSWORD)
export UPCLOUD_USERNAME UPCLOUD_PASSWORD
unexport UPCLOUD_TOKEN
else ifeq ($(_STAGING_PRIMARY_CREDENTIALS)$(_STAGING_ALIAS_CREDENTIALS)$(_STAGING_TOKEN_CREDENTIAL),00110)
override UPCLOUD_USERNAME := $(value UPCLOUD_API_USERNAME)
override UPCLOUD_PASSWORD := $(value UPCLOUD_API_PASSWORD)
export UPCLOUD_USERNAME UPCLOUD_PASSWORD
unexport UPCLOUD_TOKEN
else ifeq ($(_STAGING_PRIMARY_CREDENTIALS)$(_STAGING_ALIAS_CREDENTIALS)$(_STAGING_TOKEN_CREDENTIAL),00001)
override UPCLOUD_TOKEN := $(value UPCLOUD_TOKEN)
export UPCLOUD_TOKEN
unexport UPCLOUD_USERNAME UPCLOUD_PASSWORD
else
$(error staging cleanup requires exactly one UpCloud credential mode)
endif
unexport UPCLOUD_API_USERNAME UPCLOUD_API_PASSWORD
unexport VULTR_API_KEY
endif
unexport TF_VAR_vultr_api_key
endif

# Tailnet enrollment is an ambient one-node capability. Reject command-line
# Make data before it can enter implicit exports or recipe expansion.
ifneq ($(filter deploy dry-run deploy-canary tailnet-network-promote,$(MAKECMDGOALS)),)
ifneq ($(filter-out undefined environment,$(origin TAILSCALE_AUTH_KEY)),)
$(error Tailnet enrollment credentials must come from the environment)
endif
ifneq ($(origin TAILSCALE_AUTH_KEY),undefined)
override TAILSCALE_AUTH_KEY := $(value TAILSCALE_AUTH_KEY)
export TAILSCALE_AUTH_KEY
endif
endif

HOSTS   ?=
COHORTS ?=
SOPS_FILES ?=
AWG_EVIDENCE_INVENTORY ?=
AWG_EVIDENCE_VARS ?=
ANSIBLE_LIMIT ?=
ANSIBLE_EXTRA_VARS_FILE ?=
DEPLOY_SSH_CONTEXTS_FILE ?=
DEPLOY_PROMOTION_CONFIG_FILE ?=
DEPLOY_SSH_BASELINE_FAILURE_RECEIPTS_FILE ?=
NETWORK_EXPOSURE_CONFIG ?=

TF_ROOT       := terraform/providers/$(PROVIDER)
TF_ENV        := ./scripts/terraform-env.sh
ANSIBLE_DIR   := ansible
RUNTIME_DIR   ?= $(if $(XDG_RUNTIME_DIR),$(XDG_RUNTIME_DIR),$(if $(TMPDIR),$(TMPDIR),/tmp)/vpn-provision-$(shell id -u))
CLOUD_INIT_IMAGE ?= ubuntu:24.04@sha256:4fbb8e6a8395de5a7550b33509421a2bafbc0aab6c06ba2cef9ebffbc7092d90
SECRETS_FILE  ?= $(RUNTIME_DIR)/vpn-$(ENV).secrets.yaml
SOPS_FILE     ?= $(HOME)/.config/vpn-provision/$(ENV).secrets.sops.yaml
# Absolute directory holding <provider>/<env>.tfvars outside this checkout (the ops repository).
export TFVARS_ROOT ?=
ifneq ($(filter command line environment,$(origin TFVARS_ROOT)),)
override TFVARS_ROOT := $(value TFVARS_ROOT)
endif
ifneq ($(TFVARS_ROOT),)
ifeq ($(filter /%,$(TFVARS_ROOT)),)
$(error TFVARS_ROOT must be an absolute path)
endif
endif
# Absolute directory holding <provider>.s3.tfbackend files (the ops repository).
export TF_BACKEND_ROOT ?=
ifneq ($(filter command line environment,$(origin TF_BACKEND_ROOT)),)
override TF_BACKEND_ROOT := $(value TF_BACKEND_ROOT)
endif
ifneq ($(TF_BACKEND_ROOT),)
ifeq ($(filter /%,$(TF_BACKEND_ROOT)),)
$(error TF_BACKEND_ROOT must be an absolute path)
endif
endif
TFPLAN        := $(TF_ROOT)/$(ENV).tfplan
ZIZMOR_VERSION := 1.29.0
PROMTOOL_VERSION := 3.15.1
DEPLOY_SOURCE_REVISION ?= $(shell ./scripts/deploy-source-identity.sh --revision 2>/dev/null)
DEPLOYABLE_SOURCE_DIGEST ?= $(shell ./scripts/deploy-source-identity.sh --digest 2>/dev/null)

export ANSIBLE_CONFIG := $(ANSIBLE_DIR)/ansible.cfg
export NETWORK_EXPOSURE_CONFIG
export PROVIDER ENV CLIENT PLAN HOST VANTAGE REALITY_TARGET_VANTAGE LIVENESS_CONFIG DEPLOY_SOURCE_REVISION DEPLOYABLE_SOURCE_DIGEST
INSPECT_HOSTS ?=
INSPECT_INVENTORY ?= $(ANSIBLE_DIR)/inventory/generated.ini
INSPECT_KNOWN_HOSTS ?= $(HOME)/.ssh/known_hosts
export INSPECT_HOSTS INSPECT_INVENTORY INSPECT_KNOWN_HOSTS

.PHONY: help init validate plan apply inventory wait decrypt require-inventory require-exact-node require-clean-source validate-ansible-extra-vars dry-run deploy tailnet-network-promote backup-configure deploy-canary os-maintenance verify tag-known-good source-drift security-verify security-audit clean \
        pre-deploy-check network-exposure-review \
        rollback-xray rollback-config rotate-credentials rotate-credentials-check check-prereqs \
        destroy backup-state restore-state burn-check diff-secrets emit-singbox emit-incy emit-incy-config emit-xray emit-awg emit-bundle install-hooks \
        molecule-test smoke-test validate-target monitor-reality-target renew-self-steal-cert probe-sni-survival scan-targets blue-green \
        spot-check-secrets bootstrap-secrets probe-asn hoster-placement-check transport-activation-check probe-matrix-control probe-matrix-cell probe-matrix-tools emit-probe-matrix-profile emit-qr check-certs \
        audit-permissions asn-drift check-ip-reputation issue-bootstrap naive-issue naive-revoke naive-readout \
        test-tls-policing probe-payload-throttle fleet-status drift-since-tag fleet-rotate \
        snell-refinement \
        protocol-liveness monitor-protocol-liveness install-liveness-sentinel \
        prepare-disposable-liveness provision-disposable-liveness-runtime install-disposable-liveness-sentinel protocol-liveness-disposable deonboard-disposable-liveness retire-expired-disposable-liveness \
        watch-spare promote-spare probing-summary xray-diagnostics tspu-canary \
        emit-sbom molecule-full-stack audit-log audit-log-append pyinfra-audit \
        setup-yubikey check-killswitch install-operator-crons \
        remove-operator-crons issue-sub-token sub-reads \
        observability-render observability-check observability-validate observability-status observability-host-bootstrap observability-pki-prepare \
        observability-drill observability-deploy observability-rotate observability-rollback \
        observability-remove observability-silence-create observability-silence-delete observability-staging-prepare observability-staging-materialize observability-staging-acceptance \
        observability-staging-cleanup-preflight observability-staging-cleanup-snapshot observability-staging-cleanup-seal observability-staging-cleanup-validate observability-staging-cleanup \
        awg-evidence-provision \
        native-naive-build test-native-runtime test-probe-matrix-mtproto test-unit test-unit-profile test-unit-shard snapshot-check snapshot-update public-site-new public-site-build public-site-check public-site-status validate-secrets \
        actionlint-check zizmor-check zizmor-test cloud-init-schema tf-test yamllint-check shellcheck \
        ci-fast bats-test vpnd-test vpnd-lint python-lint vpnd-dependency-check vpnd-package-check vpnd-parity-check vpnd-mutants tf-policy-verify \
        task-tools task-check task-list task-ready task-graph task-federation \
        docs-reference docs-check check

help:
	@echo "  maintenance                Generate, prepare, preview, check, start, resume or inspect existing-node maintenance"
	@echo "  release-inputs             Prepare or verify release inputs against actual checksum-pinned archives"
	@echo "  operator-kit               Audit, seal, upload or verify encrypted private operator recovery"
	@echo "  operator-schedule          Prepare, render, install, run or inspect scheduled drift and verified backups"
	@echo "  routine-backup             Run verified kit backup with only its restricted SOPS credential profile"
	@echo "vpn-deploy Makefile"
	@echo "  repository-policy-plan     Preview managed GitHub rules, merge settings, and release integrity"
	@echo "  repository-policy-apply    Apply reviewed GitHub repository policy and verify readback"
	@echo "  operator-release-check    Verify local release archives and selected APT policy"
	@echo "  operator-diagnostics      Capture bounded encrypted command diagnostics"
	@echo "  operator-kit-check        Check selected catalog-bound private material"
	@echo "  operator-kit-seal         Seal selected private material with a manifest"
	@echo "  operator-kit-verify-backup Download and verify the selected encrypted B2 copy"
	@echo "  workspace-status  Read-only local checkout provenance (no fetch or fleet configuration)"
	@echo ""
	@echo "Variables (override on command line):"
	@echo "  PROVIDER  current: $(PROVIDER)  (upcloud | hetzner | vultr | scaleway)"
	@echo "  ENV       current: $(ENV)       (prod | staging)"
	@echo "  ANSIBLE_LIMIT             Host/group limit for live Ansible targets; exactly one alias for rotate-credentials and rollback-*"
	@echo "  ANSIBLE_EXTRA_VARS_FILE   Optional limited same-owner mode-0600 YAML; requires ANSIBLE_LIMIT"
	@echo "  DEPLOY_SSH_CONTEXTS_FILE  Required mode-0600 JSON mapping: exact alias → 2–8 SSH contexts"
	@echo "  DEPLOY_PROMOTION_CONFIG_FILE  Deploy-only mode-0600 JSON mapping: exact alias → promotion proof config"
	@echo "  DEPLOY_SSH_BASELINE_FAILURE_RECEIPTS_FILE  Deploy-only mode-0600 JSON mapping: exact alias → fresh private baseline failure receipt"
	@echo ""
	@echo "── DAY-1 ──────────────────────────────────────────────────────────────"
	@echo "  check-prereqs              Check exact local tool/package pins without fleet configuration"
	@echo "  bootstrap-secrets …        Generate full crypto + SOPS-encrypt"
	@echo "  setup-yubikey [REENCRYPT=1]  Hardware-backed age identity on YubiKey"
	@echo "  scan-targets {SEEDS=…|CIDR=…|CRAWL=…}  Discover REALITY targets (RealiTLScanner)"
	@echo "  validate-target            Bounded REALITY target validation (local hygiene only)"
	@echo "  monitor-reality-target     Daily ASN/path signal from an explicit filtered VANTAGE"
	@echo "  renew-self-steal-cert      Reissue the P0 self-steal pair into a new SOPS document when due"
	@echo "  probe-sni-survival         EXIT_IP=… bare/www SNI survival probe (run from a filtered vantage)"
	@echo "  probe-asn HOST=…           Team Cymru ASN lookup"
	@echo "  hoster-placement-check     TCP entry on a hoster family without UDP (HOSTS, COHORTS; no state)"
	@echo "  transport-activation-check Missing fallback activation preconditions (HOSTS, COHORTS; CONFIG_ONLY=1)"
	@echo "  install-hooks              Install pre-commit hooks"
	@echo "  task-tools                 Install pinned mdtask and OpenSpec tools"
	@echo "  task-check                 Validate task, mdtask, OpenSpec, board, and history contracts"
	@echo "  task-list                  List portfolio tasks"
	@echo "  task-ready                 Show the unblocked execution frontier"
	@echo "  task-graph                 Render the local task dependency graph"
	@echo "  task-federation PEER_ROOT=…  Validate the combined RIPDPI backlog graph"
	@echo ""
	@echo "── DEPLOY LIFECYCLE ───────────────────────────────────────────────────"
	@echo "  init                       tofu init in $(TF_ROOT)"
	@echo "  validate                   fmt + validate + gitleaks + ansible-lint"
	@echo "  decrypt                    sops --decrypt → $(SECRETS_FILE)"
	@echo "  plan                       tofu plan -out=$(TFPLAN)"
	@echo "  apply                      tofu apply $(TFPLAN)"
	@echo "  inventory                  Render Ansible inventory from TF outputs"
	@echo "  wait                       Wait for cloud-init to finish"
	@echo "  pre-deploy-check           spot-check-secrets + check-certs (auto for deploy/verify; SKIP_PRECHECK=1 skips all but the placeholder check)"
	@echo "  backup-configure          Configure one exact ANSIBLE_LIMIT during an exclusive stopped-backup window; never runs backups or timers"
	@echo "  dry-run                    Serial exact-node check; requires DEPLOY_SSH_CONTEXTS_FILE"
	@echo "  migrate-ssh-ownership      Exact SSH ownership or observer hardening transaction"
	@echo "  staging-tailnet-controller-loss-test  Prove autonomous lease recovery after controller SIGKILL"
	@echo "  staging-tailnet-reboot-recovery-test  Prove two-phase recovery across a real reboot"
	@echo "  deploy                     Serial exact-node transaction; requires promotion and fresh baseline-failure receipt mappings"
	@echo "  deploy-canary              Deploy ENV=canary through the normal deploy flow"
	@echo "  os-maintenance             Rolling full OS upgrade + required reboot + verification"
	@echo "  verify                     ACTIVE checks; watchdog may restart services; records a known-good receipt per node"
	@echo "  tag-known-good             Tag HEAD once every node of KNOWN_GOOD_INVENTORIES passed verify at it"
	@echo "  inspect INSPECT_HOSTS=…    Passive SSH observation of exact comma-separated inventory names"
	@echo "  source-drift               Require live deployable digest to match the clean checkout"
	@echo "  security-verify            Host hardening checks (SSH/sysctl/firewall/services)"
	@echo "  staging-cleanup-manifest   Bind one provider-owned ci-staging state to a private cleanup manifest"
	@echo "  staging-cleanup-reissue    Refresh a registered idle node from its previous manifest"
	@echo "  staging-destroy            Destroy only the exact manifest-bound staging resources"
	@echo "  awg-evidence-provision     Provision the three-host AWG evidence lane (after decrypt)"
	@echo "  smoke-test                 End-to-end traffic test through every enabled profile"
	@echo "  clean                      shred $(SECRETS_FILE)"
	@echo ""
	@echo "── ROLLBACK / RECOVERY ────────────────────────────────────────────────"
	@echo "  rollback-xray              Roll Xray back to ROLLBACK_XRAY_VERSION=vX.Y.Z on one node (ANSIBLE_LIMIT=<alias>)"
	@echo "  rollback-config            Revert Xray to .prev config on one node (ANSIBLE_LIMIT=<alias>)"
	@echo "  rotate-credentials         Rotate per-client UUIDs / passwords / peer keys on one node (ANSIBLE_LIMIT=<alias>, repeat per node)"
	@echo "  destroy                    Safe tofu destroy (double confirmation)"
	@echo "  backup-state               age-encrypt the current remote OpenTofu state"
	@echo "  restore-state              list state versions; STATE_VERSION=<id> restores one"
	@echo "  drift-since-tag            Diff fleet against last vpn-deploy-known-good-* tag"
	@echo "  blue-green GREEN_ENV=… GREEN_SOPS_FILE=… DEVICE_MIGRATION_PLAN=…  Replace with device handover"
	@echo "  recovery ACTION=… RECOVERY_MANIFEST=…  Execute or resume an exact reviewed replacement"
	@echo "  device-lifecycle ACTION=… DEVICE_MANIFEST=…  Issue, refresh or revoke one device across the declared fleet"
	@echo "  device-migration ACTION=… DEVICE_MIGRATION_PLAN=…  Plan, prepare, publish and verify device handover"
	@echo "  fleet-rotate PLAN=…        Authenticated survivor floor and exact-plan resume"
	@echo "  protocol-liveness LIVENESS_CONFIG=…  Pull sentinel probes and evaluate quorum"
	@echo "  monitor-protocol-liveness LIVENESS_CONFIG=…  Persist and alert on protocol-liveness transitions"
	@echo "  install-liveness-sentinel LIVENESS_CONFIG=… SENTINEL=… CLIENT=…  Secure sentinel onboarding"
	@echo "  prepare-disposable-liveness EXECUTOR_PROFILE=… EXECUTOR_MANIFEST=…  Create one no-mount executor"
	@echo "  provision-disposable-liveness-runtime EXECUTOR_MANIFEST=… RUNTIME_WORK_DIR=… [STAGING_TRUST_ANCHOR=…]  Install pinned sentinel runtimes and an optional staging TLS anchor into the executor"
	@echo "  prepare-disposable-promotion-intent  Assemble private intent/mapping locally from PROMOTION_* environment inputs"
	@echo "  install-disposable-liveness-sentinel …  Bind and onboard one disposable sentinel from stdin"
	@echo "  protocol-liveness-disposable …  Evaluate one exact executor-bound report"
	@echo "  deonboard-disposable-liveness …  Remove the exact assignment after guarded provider absence"
	@echo "  retire-unbound-staging-client …  Remove one unbound issued staging identity after verified absence"
	@echo "  retire-unbound-staging-executor  Remove its never-bound prepared executor after client retirement"
	@echo "  retire-expired-disposable-liveness EXECUTOR_MANIFEST=… EXECUTOR_RECEIPT=…  Remove an expired executor that was never assigned"
	@echo "  watch-spare                Cron: probe blue, push OTP-gated promote alert"
	@echo "  promote-spare OTP=…        Consume OTP and swing traffic to GREEN_ENV"
	@echo ""
	@echo "── CLIENT / DELIVERY ──────────────────────────────────────────────────"
	@echo "  emit-xray CLIENT=…         Native Xray P1 JSON (one loopback SOCKS listener per endpoint)"
	@echo "  emit-singbox CLIENT=…      Official sing-box P0/P2 JSON (multi-host + cohort aware)"
	@echo "  emit-incy CLIENT=… OUTPUT=…  INCY P0/P1/Hysteria2 share links in a new owner-only file"
	@echo "  emit-incy-config RECIPIENT=… OUTPUT=…  Four-line INCY config for a recipient from an issued artifact"
	@echo "  emit-awg CLIENT=…          AmneziaWG wg-quick .conf for a named peer"
	@echo "  emit-bundle CLIENT=…       RIPDPI P0/P1/P2 JSON with ripdpi extension"
	@echo "  emit-qr CLIENT=…           PNG QR for the client (TYPE=singbox|uri, OUT=path)"
	@echo "  issue-bootstrap CLIENT=…   Issue a one-time /bootstrap/<token> URL"
	@echo "  naive-issue/revoke/readout CLIENT=…  Manage one encrypted Naive device (SOPS_FILE=…)"
	@echo "  issue-sub-token CLIENT=…   Issue a long-lived /sub/<token> URL (FORMAT=singbox|ripdpi EXPIRES=… QR=1)"
	@echo "  client-drift CLIENT=…      Compare a device's last delivery identity with current inputs"
	@echo "  sub-reads [SINCE=… ROUTE=… LIMIT=…]  Pull the server-side read-audit log"
	@echo "  check-killswitch BUNDLE=…  Validate the kill-switch properties of a bundle"
	@echo ""
	@echo "── PRE-DEPLOY GUARDS ──────────────────────────────────────────────────"
	@echo "  spot-check-secrets         Decrypted-secrets audit (placeholders, credentials, …)"
	@echo "  check-certs                selected-profile SAN / trust / validity / server purpose / key match"
	@echo "  audit-permissions          Local FS: age key 0600, no stray plaintext"
	@echo "  diff-secrets               Drift: deployed config vs current secrets"
	@echo ""
	@echo "── OBSERVABILITY / DEFENSIVE ──────────────────────────────────────────"
	@echo "  observability-{render,validate}  Local template/syntax validation"
	@echo "  observability-{check,status}  Explicit exact-host inspection"
	@echo "  observability-pki-prepare  Encrypt private-IP SAN PKI for existing collector/observer"
	@echo "  observability-{drill,deploy,rotate,rollback,remove}  Confirmed exact-host lifecycle"
	@echo "  observability-staging-prepare  Create a new private staging input root"
	@echo "  observability-staging-materialize  Decrypt the prepared runtime fragment locally"
	@echo "  observability-staging-acceptance  Advance one fixed disposable acceptance row"
	@echo "  observability-staging-cleanup-{preflight,snapshot,seal,validate}  Prepare exact three-provider cleanup"
	@echo "  observability-staging-cleanup  Destroy sealed staging scope and prove provider absence"
	@echo "  burn-check                 External IP reachability probe"
	@echo "  asn-drift                  Alert on VPS ASN reassignment"
	@echo "  check-ip-reputation        Spamhaus / optional FireHOL file / AbuseIPDB"
	@echo "  probing-summary            7-day Xray/nginx/honeypot rollup"
	@echo "  xray-diagnostics           Fresh redacted Xray counters via local StatsService"
	@echo "  tspu-canary                Daily DPI rule-drift probes (in-cohort box)"
	@echo "  test-tls-policing HOST=…   Probe the ~12-concurrent-TLS policing rule"
	@echo "  probe-payload-throttle HOST=… Probe per-ASN ~16 KiB payload throttling (CONNECTION=1: per-connection cuts)"
	@echo "  snell-refinement BUNDLE=… CONFIG=… VANTAGE=…  Run staged Snell refinement matrix"
	@echo "  fleet-status [HOSTS=…]     Strict inventory observations; client health remains separate"
	@echo "  install-operator-crons     Wire all of the above into crontab as a managed block"
	@echo "  remove-operator-crons      Strip the vpn-deploy cron block"
	@echo ""
	@echo "── AUDIT / SUPPLY CHAIN ───────────────────────────────────────────────"
	@echo "  audit-log                  Decrypt and print the credential-issuance log"
	@echo "  audit-log-append ACTION=…  Append a record (operator-driven hook)"
	@echo "  emit-sbom                  CycloneDX SBOM of pinned binaries → sbom/<label>.json"
	@echo "  security-audit             Non-blocking host audit report (Lynis/listeners/systemd/nft/sshd/sysctl)"
	@echo "  pyinfra-audit              Experimental read-only host audit (requires PYINFRA_HOSTS=host[,host])"
	@echo ""
	@echo "── TEST / CI ──────────────────────────────────────────────────────────"
	@echo "  test-unit                  Run portable pytest tests; selected skips fail"
	@echo "  test-unit-shard            Run one balanced pytest group (PYTEST_GROUP=1..4)"
	@echo "  test-unit-profile          Refresh durations with a complete portable run"
	@echo "  test-native-runtime        Run native integration tests in disposable Linux root environment"
	@echo "  test-four-transport-native Complete four-transport source/client acceptance in isolated Linux"
	@echo "  test-awg-source-candidate  Build and exercise exact AWG source pairs in local Docker (build-gate required)"

	@echo "  transport-native-acceptance  Complete local four-protocol traffic, isolation and recovery suites"
	@echo "  test-xhttp-delivery-matrix  Compare direct endpoints and typed XHTTP profiles with real engines"
	@echo "  test-reality-target-validation  Exercise controlled TLS identities and bounded cleanup"
	@echo "  test-awg-dualstack-runtime  Exercise dual-stack AWG forwarding, MTU and compensation in the isolated native lab"
	@echo "  verify-awg-dualstack-client-evidence Validate invocation-bound Android native-core evidence from PEER_ROOT"
	@echo "  test-transport-runtime-acceptance  Run complete consumer transactions in a separate fresh Linux root"
	@echo "  test-probe-matrix-mtproto   Run the compiled Go helper tests"
	@echo "  snapshot-check             Diff every Jinja render against tests/snapshot/golden/"
	@echo "  snapshot-update            Refresh the goldens (run after intentional change)"
	@echo "  public-site-new            Create a private site identity and brief (PUBLIC_SITE_DIR, PUBLIC_SITE_URL, PUBLIC_SITE_NAME, PUBLIC_SITE_SUBJECT)"
	@echo "  public-site-build          Build the site bundle from identity, theme and articles (PUBLIC_SITE_DIR, PUBLIC_SITE_BUNDLE)"
	@echo "  public-site-check          Refuse a bundle that shares content with the bundled site or a peer (PUBLIC_SITE_BUNDLE, PUBLIC_SITE_URL, PUBLIC_SITE_PEERS)"
	@echo "  public-site-status         Report unpublished generations and days of material left (PUBLIC_SITE_BUNDLE)"
	@echo "  validate-secrets           jsonschema check (strict if SECRETS_FILE is set)"
	@echo "  validate-bundle            jsonschema + fingerprint check of a ripdpi bundle (BUNDLE=… or example)"
	@echo "  actionlint-check           Validate every GitHub Actions workflow"
	@echo "  zizmor-check               Audit owned GitHub automation (strict, offline)"
	@echo "  cloud-init-schema          Render shared cloud-init and run cloud-init schema"
	@echo "  tf-test                    tofu test for all provider roots"
	@echo "  yamllint-check             Lint repository YAML with the CI configuration"
	@echo "  shellcheck                 Lint every operator shell script"
	@echo "  ci-fast                    Portable CI-parity bundle (excludes native Linux lane, Molecule and validate)"
	@echo "  bats-test                  Run bats shell tests (tests/bats/)"
	@echo "  vpnd-test                  complete Python vpnd test suite"
	@echo "  vpnd-lint                  Python lint and type checks"
	@echo "  python-lint                Lint Python outside vpnd for error classes (scripts, roles, tools)"
	@echo "  vpnd-dependency-check      audit hash-locked Python runtime dependencies"
	@echo "  vpnd-package-check         verify installed Python release artifacts"
	@echo "  tf-policy-verify           Run pinned Conftest policy tests without provider credentials"
	@echo "  network-exposure-review    Validate signed policy without changing managed hosts"
	@echo "  molecule-test ROLE=<name>  Run one role's molecule scenario"
	@echo "  molecule-full-stack        site.yml end-to-end inside a Docker container"

check-prereqs:
	@python3 scripts/check-prereqs.py

init:
	PROVIDER=$(PROVIDER) ENV=$(ENV) $(TF_ENV) init

# validate and tf-test share one backend-free OpenTofu data directory per
# provider: providers install once per invocation and `make -j` never runs two
# inits on the same directory.
TF_PROVIDER_ROOTS := $(addprefix terraform/providers/,upcloud hetzner vultr scaleway)
# Operations roots hold no VPN node; they share tests and validation, not the provider workflow.
TF_OPS_ROOTS := terraform/ops/egress-proxy terraform/ops/porkbun
TF_VALIDATION_ROOTS := $(TF_PROVIDER_ROOTS) $(TF_OPS_ROOTS) terraform/exception/cascade-ingress
TF_VALIDATION_ENV = TF_DATA_DIR="$(CURDIR)/$$root/.terraform-env/.validation" TF_WORKSPACE=default
# Fixed, public value: tests encrypt only throwaway in-memory state.
TF_TEST_STATE_PASSPHRASE := tf-test-passphrase-not-a-secret

.PHONY: terraform-init ansible-syntax-check
terraform-init:
	@command -v tofu >/dev/null 2>&1 || { echo "missing: tofu (see mise.toml)" >&2; exit 1; }
	@for root in $(TF_VALIDATION_ROOTS); do \
	  $(TF_VALIDATION_ENV) tofu -chdir="$$root" init -backend=false -input=false -lockfile=readonly >/dev/null || exit 1; \
	done

ansible-syntax-check:
	@command -v ansible-playbook >/dev/null 2>&1 || { echo "missing: ansible-playbook" >&2; exit 1; }
	@echo "== ansible syntax =="; cd $(ANSIBLE_DIR) && ansible-playbook playbooks/site.yml --syntax-check -i 'localhost,' && ansible-playbook playbooks/egress-proxy.yml --syntax-check -i 'localhost,' && ansible-playbook playbooks/payload-origin.yml --syntax-check -i 'localhost,'

validate: terraform-init ansible-syntax-check
	@for root in $(TF_VALIDATION_ROOTS); do \
	  tofu -chdir="$$root" fmt -check -recursive || exit 1; \
	  $(TF_VALIDATION_ENV) tofu -chdir="$$root" validate || exit 1; \
	done
	gitleaks git --redact --no-banner .
	gitleaks git --staged --redact --no-banner .
	ANSIBLE_CONFIG=$(ANSIBLE_DIR)/ansible.cfg ansible-lint $(ANSIBLE_DIR)

decrypt:
	SECRETS_FILE="$(SECRETS_FILE)" SOPS_FILE="$(SOPS_FILE)" ./scripts/decrypt-secrets.sh

# Blue-green passes one absolute saved-plan path for its review and apply.
ifneq ($(filter command line environment,$(origin TF_PLAN_FILE)),)
override TF_PLAN_FILE := $(value TF_PLAN_FILE)
endif
plan apply: export TF_PLAN_FILE := $(TF_PLAN_FILE)
plan: export PROVIDER := $(PROVIDER)
plan: export ENV := $(ENV)
plan:
	@tfvars="$$(python3 scripts/tofu_tfvars.py "$$PROVIDER" "$$ENV")" || exit 2; \
	  test -f "$$tfvars" || { echo "missing $$tfvars — copy from .example and fill"; exit 1; }; \
	  case "$$TF_PLAN_FILE" in ""|/*) ;; *) echo 'TF_PLAN_FILE must be absolute' >&2; exit 2 ;; esac; \
	  $(TF_ENV) plan -lock=false \
	  -var-file="$$tfvars" \
	  -out="$${TF_PLAN_FILE:-$$ENV.tfplan}"
	PROVIDER=$(PROVIDER) ENV=$(ENV) ./scripts/policy-plan.sh check

apply:
	PROVIDER=$(PROVIDER) ENV=$(ENV) ./scripts/policy-plan.sh apply

inventory:
	PROVIDER=$(PROVIDER) ENV=$(ENV) HOSTS="$(HOSTS)" COHORTS="$(COHORTS)" \
	  INVENTORY_OUTPUT="$(ANSIBLE_INVENTORY)" ./scripts/render-inventory.sh

network-exposure-review:
	@exec /usr/bin/env -i \
	  PATH="$$PATH" HOME="$$HOME" \
	  LANG="$${LANG:-C}" LC_ALL="$${LC_ALL:-}" LC_CTYPE="$${LC_CTYPE:-}" TZ="$${TZ:-UTC}" \
	  PYTHONNOUSERSITE=1 PYTHONDONTWRITEBYTECODE=1 \
	  NETWORK_EXPOSURE_CONFIG='$(NETWORK_EXPOSURE_CONFIG)' ANSIBLE_LIMIT='$(ANSIBLE_LIMIT)' \
	  python3 ./scripts/network-exposure-review-controller.py

wait:
	PROVIDER=$(PROVIDER) ENV=$(ENV) ./scripts/wait-cloud-init.sh

# The incident verbs bind one inventory alias. Capture it as literal data
# before recipes expand and hand it to them through the environment.
# ANSIBLE_LIMIT then expands to that environment reference, so no recipe,
# including the shared require-inventory, interpolates the alias into shell
# code. That reference is not an alias, so no other goal may share the
# invocation, and recipes never receive it. Verbs that do share one run in
# sequence, not concurrently under an inherited -j, because they act on the
# same node. The other operator variables (ENV, PROVIDER, SECRETS_FILE and
# the rest) are still expanded as Make and shell syntax; SCR-1792057680449496
# tracks them.
ifneq ($(filter rotate-credentials rotate-credentials-check rollback-xray rollback-config require-exact-node,$(MAKECMDGOALS)),)
ifneq ($(filter-out rotate-credentials rotate-credentials-check rollback-xray rollback-config require-exact-node,$(MAKECMDGOALS)),)
$(error the exact-node verbs cannot share an invocation with other Make goals)
endif
.NOTPARALLEL:
override EXACT_NODE_ALIAS := $(value ANSIBLE_LIMIT)
export EXACT_NODE_ALIAS
override ANSIBLE_LIMIT := $$EXACT_NODE_ALIAS
unexport ANSIBLE_LIMIT
endif

# The pattern matches the alias assertion in
# ansible/playbooks/tasks/exact-node.yml.
require-exact-node:
	@python3 -c 'import os, re; raise SystemExit(0 if re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}", os.environ.get("EXACT_NODE_ALIAS", "")) else 1)' || { echo "this live operator verb requires ANSIBLE_LIMIT=<exact inventory alias> ([A-Za-z0-9][A-Za-z0-9_.-]{0,127})"; exit 1; }

ANSIBLE_INVENTORY ?= $(ANSIBLE_DIR)/inventory/generated.ini
export ANSIBLE_INVENTORY
# Space-separated; add another rendered inventory (e.g. a split-hop pair) to
# make its vpn hosts part of the known-good tag.
KNOWN_GOOD_INVENTORIES ?= $(ANSIBLE_INVENTORY)
KNOWN_GOOD_RECEIPTS_DIR ?= $(HOME)/.config/vpn-provision/known-good
KNOWN_GOOD_MAX_AGE_HOURS ?= 24

require-inventory:
	@test -s "$(ANSIBLE_INVENTORY)" || { echo "missing generated inventory — run 'make inventory'"; exit 1; }
	@inventory=$$(ansible-inventory --list $(if $(strip $(ANSIBLE_LIMIT)),--limit "$(ANSIBLE_LIMIT)")) && \
	  printf '%s\n' "$$inventory" | python3 scripts/require-vpn-selection.py || { echo "inventory limit selects no VPN hosts or inventory is invalid"; exit 1; }

require-clean-source:
	@test -n "$(DEPLOY_SOURCE_REVISION)" && test -n "$(DEPLOYABLE_SOURCE_DIGEST)" || { echo "cannot derive deploy source identity"; exit 1; }
	@test -z "$$(git status --porcelain --untracked-files=normal)" || { echo "deployment and live source verification require a clean git checkout"; exit 1; }

validate-ansible-extra-vars:
	@if [ -n "$(ANSIBLE_EXTRA_VARS_FILE)" ]; then \
	  test -n "$(ANSIBLE_LIMIT)" || { echo "ANSIBLE_EXTRA_VARS_FILE requires ANSIBLE_LIMIT"; exit 1; }; \
	  test -f "$(ANSIBLE_EXTRA_VARS_FILE)" || { echo "missing $(ANSIBLE_EXTRA_VARS_FILE)"; exit 1; }; \
	  ANSIBLE_EXTRA_VARS_FILE="$(ANSIBLE_EXTRA_VARS_FILE)" python3 -c 'import os, stat; p = os.environ["ANSIBLE_EXTRA_VARS_FILE"]; s = os.stat(p, follow_symlinks=False); ok = stat.S_ISREG(s.st_mode) and not os.path.islink(p) and s.st_uid == os.geteuid() and stat.S_IMODE(s.st_mode) == 0o600; raise SystemExit(0 if ok else 1)' || { echo "ANSIBLE_EXTRA_VARS_FILE must be a same-owner regular non-symlink file with mode 0600"; exit 1; }; \
	  python3 ./scripts/validate-ansible-extra-vars.py "$(ANSIBLE_EXTRA_VARS_FILE)" || exit 1; \
	fi

pre-deploy-check:
	@test -f "$(SECRETS_FILE)" || { echo "missing $(SECRETS_FILE) — run 'make decrypt'"; exit 1; }
	@if [ "$(SKIP_PRECHECK)" = "1" ]; then \
	  echo "pre-deploy-check: spot-check and certificate checks skipped (SKIP_PRECHECK=1)"; \
	  case "$(ENV)" in ci-*) ;; *) python3 ./scripts/validate-secrets.py $(SECRETS_FILE) --strict --environment "$(ENV)" ;; esac; \
	else \
	  python3 ./scripts/validate-secrets.py $(SECRETS_FILE) --strict --environment "$(ENV)" && \
	  VPN_SECRETS_FILE=$(SECRETS_FILE) python3 ./scripts/spot-check-secrets.py && \
	  VPN_SECRETS_FILE=$(SECRETS_FILE) VPN_CERT_COHORTS="$(COHORTS)" \
	  VPN_CERT_INVENTORY="$(ANSIBLE_INVENTORY)" VPN_CERT_LIMIT="$(ANSIBLE_LIMIT)" \
	  VPN_CERT_EXTRA_VARS_FILE="$(ANSIBLE_EXTRA_VARS_FILE)" ./scripts/check-certs.sh; \
	fi

# Preserve literal operator inputs before Make exports them. Source identity is
# recomputed inside the controller's closed environment, after its privacy gate.
ifneq ($(filter deploy dry-run deploy-canary,$(MAKECMDGOALS)),)
override ANSIBLE_LIMIT := $(value ANSIBLE_LIMIT)
override ANSIBLE_TAGS := $(value ANSIBLE_TAGS)
override SKIP_PRECHECK := $(value SKIP_PRECHECK)
override SECRETS_FILE := $(if $(filter file default undefined,$(origin SECRETS_FILE)),$(SECRETS_FILE),$(value SECRETS_FILE))
override ANSIBLE_EXTRA_VARS_FILE := $(if $(filter file default undefined,$(origin ANSIBLE_EXTRA_VARS_FILE)),$(ANSIBLE_EXTRA_VARS_FILE),$(value ANSIBLE_EXTRA_VARS_FILE))
override INSPECT_KNOWN_HOSTS := $(if $(filter file default undefined,$(origin INSPECT_KNOWN_HOSTS)),$(INSPECT_KNOWN_HOSTS),$(value INSPECT_KNOWN_HOSTS))
override ANSIBLE_INVENTORY := $(if $(filter file default undefined,$(origin ANSIBLE_INVENTORY)),$(ANSIBLE_INVENTORY),$(value ANSIBLE_INVENTORY))
override DEPLOY_SSH_CONTEXTS_FILE := $(value DEPLOY_SSH_CONTEXTS_FILE)
override DEPLOY_CI_TAILNET_HANDOFF := $(value DEPLOY_CI_TAILNET_HANDOFF)
override DEPLOY_PROMOTION_CONFIG_FILE := $(value DEPLOY_PROMOTION_CONFIG_FILE)
override DEPLOY_SSH_BASELINE_FAILURE_RECEIPTS_FILE := $(value DEPLOY_SSH_BASELINE_FAILURE_RECEIPTS_FILE)
override DEPLOY_REQUIRE_NO_CHANGES := $(value DEPLOY_REQUIRE_NO_CHANGES)
override TAILNET_NETWORK_CONFIG := $(value TAILNET_NETWORK_CONFIG)
endif
deploy dry-run deploy-canary: override DEPLOY_SOURCE_REVISION :=
deploy dry-run deploy-canary: override DEPLOYABLE_SOURCE_DIGEST :=
deploy dry-run: export DEPLOY_LIMIT = $(ANSIBLE_LIMIT)
deploy dry-run: export DEPLOY_TAGS = $(ANSIBLE_TAGS)
deploy dry-run: export DEPLOY_SKIP_PRECHECK = $(SKIP_PRECHECK)
deploy dry-run: export DEPLOY_SECRETS_FILE = $(SECRETS_FILE)
deploy dry-run: export DEPLOY_EXTRA_VARS_FILE = $(ANSIBLE_EXTRA_VARS_FILE)
deploy dry-run: export DEPLOY_KNOWN_HOSTS = $(INSPECT_KNOWN_HOSTS)
deploy dry-run: export DEPLOY_INVENTORY = $(ANSIBLE_INVENTORY)
deploy dry-run: export DEPLOY_SSH_CONTEXTS_FILE := $(DEPLOY_SSH_CONTEXTS_FILE)
deploy dry-run: export DEPLOY_CI_TAILNET_HANDOFF := $(DEPLOY_CI_TAILNET_HANDOFF)
deploy dry-run: export DEPLOY_PROMOTION_CONFIG_FILE := $(DEPLOY_PROMOTION_CONFIG_FILE)
deploy dry-run: export DEPLOY_SSH_BASELINE_FAILURE_RECEIPTS_FILE := $(DEPLOY_SSH_BASELINE_FAILURE_RECEIPTS_FILE)
deploy dry-run: export DEPLOY_ENV = $(ENV)
deploy dry-run: export DEPLOY_PROVIDER = $(PROVIDER)
# Optional finite coverage silence on the collector (docs/how-to/deploy.md); literal values.
deploy: export DEPLOY_SILENCE_OWNER := $(value DEPLOY_SILENCE_OWNER)
deploy: export DEPLOY_SILENCE_COLLECTOR := $(value DEPLOY_SILENCE_COLLECTOR)
deploy: export DEPLOY_SILENCE_ENVIRONMENT := $(value DEPLOY_SILENCE_ENVIRONMENT)
deploy: export DEPLOY_SILENCE_INVENTORY := $(value DEPLOY_SILENCE_INVENTORY)
dry-run:
	@python3 scripts/deploy-controller.py dry-run

deploy:
	@python3 scripts/deploy-controller.py deploy

tailnet-network-promote:
	@test -n "$$TAILNET_NETWORK_CONFIG" || { echo "TAILNET_NETWORK_CONFIG required"; exit 1; }
	@python3 scripts/tailnet-network-controller.py --config "$$TAILNET_NETWORK_CONFIG"

# Capture caller data as simple variables before implicit environment export can
# expand Make functions. Repository-defined default paths still resolve normally.
ifneq ($(filter backup-configure,$(MAKECMDGOALS)),)
ifneq ($(MAKECMDGOALS),backup-configure)
$(error backup-configure must be invoked as the only Make goal)
endif
override ANSIBLE_LIMIT := $(value ANSIBLE_LIMIT)
override SECRETS_FILE := $(if $(filter file default undefined,$(origin SECRETS_FILE)),$(SECRETS_FILE),$(value SECRETS_FILE))
override ANSIBLE_EXTRA_VARS_FILE := $(if $(filter file default undefined,$(origin ANSIBLE_EXTRA_VARS_FILE)),$(ANSIBLE_EXTRA_VARS_FILE),$(value ANSIBLE_EXTRA_VARS_FILE))
override DEPLOY_SOURCE_REVISION :=
override DEPLOYABLE_SOURCE_DIGEST :=
endif
backup-configure: export BACKUP_CONFIGURE_INVENTORY = $(ANSIBLE_DIR)/inventory/generated.ini
backup-configure: export BACKUP_CONFIGURE_HOST = $(ANSIBLE_LIMIT)
backup-configure: export BACKUP_CONFIGURE_SECRETS_FILE = $(SECRETS_FILE)
backup-configure: export BACKUP_CONFIGURE_EXTRA_VARS_FILE = $(ANSIBLE_EXTRA_VARS_FILE)
backup-configure:
	@python3 scripts/backup-configure.py controller

deploy-canary: export CANARY_SECRETS_FILE = $(SECRETS_FILE)
deploy-canary: export CANARY_SOPS_FILE = $(SOPS_FILE)
deploy-canary:
	@case "$${CANARY_SECRETS_FILE##*/}" in vpn-canary.secrets.yaml) ;; \
	  *) echo "refusing deploy-canary: SECRETS_FILE must name vpn-canary.secrets.yaml" >&2; exit 2 ;; esac
	@case "$${CANARY_SOPS_FILE##*/}" in canary.secrets.sops.yaml) ;; \
	  *) echo "refusing deploy-canary: SOPS_FILE must name canary.secrets.sops.yaml" >&2; exit 2 ;; esac
	$(MAKE) ENV=canary deploy

os-maintenance: require-clean-source require-inventory validate-ansible-extra-vars pre-deploy-check
	VPN_SECRETS_FILE="$(SECRETS_FILE)" \
	ansible-playbook $(ANSIBLE_DIR)/playbooks/os-maintenance.yml \
	  $(if $(strip $(ANSIBLE_LIMIT)),--limit "$(ANSIBLE_LIMIT)") \
	  $(if $(strip $(ANSIBLE_EXTRA_VARS_FILE)),--extra-vars "@$(ANSIBLE_EXTRA_VARS_FILE)")
	$(MAKE) verify ANSIBLE_LIMIT="$(ANSIBLE_LIMIT)" ANSIBLE_EXTRA_VARS_FILE="$(ANSIBLE_EXTRA_VARS_FILE)"
	$(MAKE) security-verify ANSIBLE_LIMIT="$(ANSIBLE_LIMIT)" ANSIBLE_EXTRA_VARS_FILE="$(ANSIBLE_EXTRA_VARS_FILE)"
	@ENV=$(ENV) PROVIDER=$(PROVIDER) ./scripts/audit-log.sh append-best-effort \
	  --action os-maintenance \
	  --note "playbook=os-maintenance.yml serial=1 verified=true"

verify: require-clean-source require-inventory validate-ansible-extra-vars pre-deploy-check
	env -u ANSIBLE_SKIP_TAGS -u ANSIBLE_RUN_TAGS ENV=$(ENV) VPN_SECRETS_FILE=$(SECRETS_FILE) \
	ansible-playbook $(ANSIBLE_DIR)/playbooks/verify.yml \
	  $(if $(strip $(ANSIBLE_LIMIT)),--limit "$(ANSIBLE_LIMIT)") \
	  $(if $(strip $(ANSIBLE_EXTRA_VARS_FILE)),--extra-vars "@$(ANSIBLE_EXTRA_VARS_FILE)")
	$(MAKE) source-drift ANSIBLE_LIMIT="$(ANSIBLE_LIMIT)" ANSIBLE_EXTRA_VARS_FILE="$(ANSIBLE_EXTRA_VARS_FILE)"
	@# A failed receipt write only withholds the known-good tag; it never fails a passed verify.
	python3 ./scripts/known-good.py record --inventory "$(ANSIBLE_INVENTORY)" \
	  --receipts "$(KNOWN_GOOD_RECEIPTS_DIR)" $(if $(strip $(ANSIBLE_LIMIT)),--limit "$(ANSIBLE_LIMIT)") \
	  || echo "verify: warning: known-good receipt not recorded"

# Tags HEAD when every vpn host of every KNOWN_GOOD_INVENTORIES file passed
# make verify at this exact revision within KNOWN_GOOD_MAX_AGE_HOURS.
tag-known-good: require-clean-source
	python3 ./scripts/known-good.py tag --receipts "$(KNOWN_GOOD_RECEIPTS_DIR)" \
	  --max-age-hours "$(KNOWN_GOOD_MAX_AGE_HOURS)" \
	  $(foreach inventory,$(KNOWN_GOOD_INVENTORIES),--inventory "$(inventory)")

source-drift: require-clean-source require-inventory validate-ansible-extra-vars
	ansible-playbook $(ANSIBLE_DIR)/playbooks/source-drift.yml \
	  $(if $(strip $(ANSIBLE_LIMIT)),--limit "$(ANSIBLE_LIMIT)") \
	  $(if $(strip $(ANSIBLE_EXTRA_VARS_FILE)),--extra-vars "@$(ANSIBLE_EXTRA_VARS_FILE)")

security-verify: require-inventory validate-ansible-extra-vars pre-deploy-check
	env -u ANSIBLE_SKIP_TAGS -u ANSIBLE_RUN_TAGS ENV=$(ENV) VPN_SECRETS_FILE=$(SECRETS_FILE) \
	ansible-playbook $(ANSIBLE_DIR)/playbooks/security-verify.yml \
	  $(if $(strip $(ANSIBLE_LIMIT)),--limit "$(ANSIBLE_LIMIT)") \
	  $(if $(strip $(ANSIBLE_EXTRA_VARS_FILE)),--extra-vars "@$(ANSIBLE_EXTRA_VARS_FILE)")

security-audit:
	VPN_SECRETS_FILE=$(SECRETS_FILE) ansible-playbook $(ANSIBLE_DIR)/playbooks/security-audit.yml

xray-diagnostics: require-inventory validate-ansible-extra-vars
	ansible-playbook $(ANSIBLE_DIR)/playbooks/xray-diagnostics.yml \
	  $(if $(strip $(ANSIBLE_LIMIT)),--limit "$(ANSIBLE_LIMIT)") \
	  $(if $(strip $(ANSIBLE_EXTRA_VARS_FILE)),--extra-vars "@$(ANSIBLE_EXTRA_VARS_FILE)")

awg-evidence-provision: pre-deploy-check
	@test -f "$(ANSIBLE_DIR)/inventory/generated.ini" || { echo "missing generated inventory — run 'make inventory'"; exit 1; }
	@test -n "$(AWG_EVIDENCE_INVENTORY)" || { echo "AWG_EVIDENCE_INVENTORY=<file> required"; exit 1; }
	@test -f "$(AWG_EVIDENCE_INVENTORY)" || { echo "missing $(AWG_EVIDENCE_INVENTORY)"; exit 1; }
	@test -n "$(AWG_EVIDENCE_VARS)" || { echo "AWG_EVIDENCE_VARS=<mode-0600-file> required"; exit 1; }
	@test -f "$(AWG_EVIDENCE_VARS)" || { echo "missing $(AWG_EVIDENCE_VARS)"; exit 1; }
	@AWG_EVIDENCE_VARS="$(AWG_EVIDENCE_VARS)" python3 -c 'import os, stat; p = os.environ["AWG_EVIDENCE_VARS"]; s = os.stat(p, follow_symlinks=False); ok = stat.S_ISREG(s.st_mode) and not os.path.islink(p) and s.st_uid == os.geteuid() and stat.S_IMODE(s.st_mode) == 0o600; raise SystemExit(0 if ok else 1)' || { echo "AWG_EVIDENCE_VARS must be a same-owner regular non-symlink file with mode 0600"; exit 1; }
	VPN_SECRETS_FILE="$(SECRETS_FILE)" \
	ansible-playbook $(ANSIBLE_DIR)/playbooks/provision-real-vps-awg-nat.yml \
	  -i "$(ANSIBLE_DIR)/inventory/generated.ini" \
	  -i "$(AWG_EVIDENCE_INVENTORY)" \
	  --extra-vars "@$(AWG_EVIDENCE_VARS)"

pyinfra-audit:
	@test -n "$(PYINFRA_HOSTS)" || { echo "PYINFRA_HOSTS=host[,host...] required"; exit 1; }
	@command -v pyinfra >/dev/null 2>&1 || { echo "missing: pyinfra (optional; see requirements.in and pyinfra/README.md)"; exit 1; }
	pyinfra pyinfra/inventory.py pyinfra/deploys/read_only_audit.py

clean: export CLEAN_SECRETS_FILE = $(SECRETS_FILE)
clean:
	@set -eu; \
	if [ -L "$$CLEAN_SECRETS_FILE" ]; then \
	  rm -f -- "$$CLEAN_SECRETS_FILE" 2>/dev/null || { echo "failed to remove decrypted secrets" >&2; exit 1; }; \
	elif [ -f "$$CLEAN_SECRETS_FILE" ]; then \
	  shred -u -- "$$CLEAN_SECRETS_FILE" 2>/dev/null || \
	    rm -f -- "$$CLEAN_SECRETS_FILE" 2>/dev/null || { echo "failed to remove decrypted secrets" >&2; exit 1; }; \
	fi

.PHONY: check-ci-deploy-gate
check-ci-deploy-gate:
	python3 scripts/check-ci-deploy-gate.py

# This goal treats caller fields as literal data, not make/shell programs.
ifneq ($(filter install-ssh-recovery,$(MAKECMDGOALS)),)
ifneq ($(words $(MAKECMDGOALS)),1)
$(error install-ssh-recovery requires exactly one goal)
endif
# Source identity is derived only inside the sanitized controller environment.
override DEPLOY_SOURCE_REVISION :=
override DEPLOYABLE_SOURCE_DIGEST :=
override ANSIBLE_DEBUG := $(value ANSIBLE_DEBUG)
export ANSIBLE_DEBUG
override SSH_RECOVERY_TARGET := $(value ANSIBLE_LIMIT)
override SSH_RECOVERY_WINDOW := $(value SSH_RECOVERY_EXCLUSIVE_WINDOW)
override SSH_RECOVERY_INVENTORY := $(value SSH_RECOVERY_INVENTORY)
override SSH_RECOVERY_INVENTORY_SECTION := $(value SSH_RECOVERY_INVENTORY_SECTION)
override SSH_RECOVERY_KNOWN_HOSTS := $(value SSH_RECOVERY_KNOWN_HOSTS)
unexport ANSIBLE_LIMIT SSH_RECOVERY_EXCLUSIVE_WINDOW
unexport MAKEFLAGS MFLAGS
MAKEOVERRIDES :=
export SSH_RECOVERY_TARGET SSH_RECOVERY_WINDOW SSH_RECOVERY_INVENTORY SSH_RECOVERY_INVENTORY_SECTION SSH_RECOVERY_KNOWN_HOSTS
endif

ifneq ($(filter migrate-ssh-ownership,$(MAKECMDGOALS)),)
ifneq ($(words $(MAKECMDGOALS)),1)
$(error migrate-ssh-ownership requires exactly one goal)
endif
override SSH_OWNERSHIP_CONFIG := $(value SSH_OWNERSHIP_CONFIG)
export SSH_OWNERSHIP_CONFIG
unexport MAKEFLAGS MFLAGS
MAKEOVERRIDES :=
endif

.PHONY: install-ssh-recovery
.PHONY: bootstrap-tailnet
.PHONY: migrate-ssh-ownership
.PHONY: staging-tailnet-controller-loss-test staging-tailnet-reboot-recovery-test

bootstrap-tailnet:
	@python3 ./scripts/bootstrap-tailnet.py
.PHONY: inspect-tailnet-bootstrap
inspect-tailnet-bootstrap:
	@python3 ./scripts/inspect-tailnet-bootstrap.py

.PHONY: render-console-bootstrap
render-console-bootstrap:
	@python3 ./scripts/render-console-bootstrap.py
staging-tailnet-controller-loss-test staging-tailnet-reboot-recovery-test:
	@python3 ./scripts/staging-tailnet-recovery.py
# The controller checks debug, exact inventory and clean source before Ansible.
install-ssh-recovery:
	@python3 ./scripts/install-sshd-recovery.py

# Read the private input path from the environment, never interpolate it in a recipe.
migrate-ssh-ownership:
	@python3 ./scripts/ssh-ownership.py

# The exact-node guard runs under the always tag, so inherited tag selection
# is dropped for these verbs.
rollback-xray: require-exact-node require-inventory
	@test -n "$(ROLLBACK_XRAY_VERSION)" || { echo "ROLLBACK_XRAY_VERSION required"; exit 1; }
	env -u ANSIBLE_SKIP_TAGS -u ANSIBLE_RUN_TAGS \
	VPN_SECRETS_FILE=$(SECRETS_FILE) \
	ROLLBACK_XRAY_VERSION=$(ROLLBACK_XRAY_VERSION) \
	ansible-playbook $(ANSIBLE_DIR)/playbooks/rollback-xray.yml --limit "$(ANSIBLE_LIMIT)"

rollback-config: require-exact-node require-inventory
	env -u ANSIBLE_SKIP_TAGS -u ANSIBLE_RUN_TAGS \
	VPN_SECRETS_FILE=$(SECRETS_FILE) \
	ansible-playbook $(ANSIBLE_DIR)/playbooks/rollback-config.yml --limit "$(ANSIBLE_LIMIT)"

rotate-credentials rotate-credentials-check: require-exact-node require-clean-source require-inventory validate-ansible-extra-vars pre-deploy-check
	env -u ANSIBLE_SKIP_TAGS -u ANSIBLE_RUN_TAGS \
	VPN_SECRETS_FILE=$(SECRETS_FILE) \
	ansible-playbook $(ANSIBLE_DIR)/playbooks/rotate-credentials.yml --limit "$(ANSIBLE_LIMIT)" $(if $(filter rotate-credentials-check,$@),--check --diff,) \
	  $(if $(strip $(ANSIBLE_EXTRA_VARS_FILE)),--extra-vars "@$(ANSIBLE_EXTRA_VARS_FILE)")
	@$(if $(filter rotate-credentials-check,$@),true,ENV=$(ENV) PROVIDER=$(PROVIDER) ./scripts/audit-log.sh append-best-effort) \
	  --action rotate-credentials \
	  --note "playbook=rotate-credentials.yml node=$(ANSIBLE_LIMIT) secrets_file=$(notdir $(SECRETS_FILE))"

DESTROY_ARGS ?=

# These staging goals treat caller fields as literal data. Keep them separate
# from the free-form generic destroy surface and reject mixed goal execution.
ifneq ($(filter staging-cleanup-manifest staging-cleanup-reissue staging-destroy,$(MAKECMDGOALS)),)
export STAGING_CLEANUP_MANIFEST STAGING_CLEANUP_PREVIOUS_MANIFEST STAGING_CLEANUP_HOSTNAME STAGING_POST_DESTROY_EVIDENCE
unexport MAKEFLAGS MFLAGS
MAKEOVERRIDES :=
endif

.PHONY: staging-cleanup-manifest staging-cleanup-reissue staging-destroy
staging-cleanup-manifest staging-cleanup-reissue: override STAGING_CLEANUP_MANIFEST := $(value STAGING_CLEANUP_MANIFEST)
staging-cleanup-manifest staging-cleanup-reissue: override STAGING_CLEANUP_HOSTNAME := $(value STAGING_CLEANUP_HOSTNAME)
staging-cleanup-reissue: override STAGING_CLEANUP_PREVIOUS_MANIFEST := $(value STAGING_CLEANUP_PREVIOUS_MANIFEST)
staging-destroy: override STAGING_CLEANUP_MANIFEST := $(value STAGING_CLEANUP_MANIFEST)
staging-destroy: override STAGING_POST_DESTROY_EVIDENCE := $(value STAGING_POST_DESTROY_EVIDENCE)
staging-cleanup-manifest staging-cleanup-reissue staging-destroy: override DEPLOY_SOURCE_REVISION :=
staging-cleanup-manifest staging-cleanup-reissue staging-destroy: override DEPLOYABLE_SOURCE_DIGEST :=

staging-cleanup-manifest staging-cleanup-reissue:
	@case "$${PROVIDER}" in upcloud) guard=./scripts/staging-cleanup-guard.py ;; vultr) guard=./scripts/vultr-staging-cleanup-guard.py ;; *) echo "unsupported staging provider" >&2; exit 2 ;; esac; \
	verb=create-manifest; set --; \
	if [ "$@" = staging-cleanup-reissue ]; then verb=reissue-manifest; set -- --previous-manifest "$${STAGING_CLEANUP_PREVIOUS_MANIFEST}"; fi; \
	"$$guard" "$$verb" "$$@" \
	  --output "$${STAGING_CLEANUP_MANIFEST}" \
	  --provider "$${PROVIDER}" \
	  --environment "$${ENV}" \
	  --workspace "$${ENV}" \
	  --hostname "$${STAGING_CLEANUP_HOSTNAME}"

staging-destroy:
	@./scripts/destroy.sh --non-interactive \
	  --staging-manifest "$${STAGING_CLEANUP_MANIFEST}" \
	  --post-destroy-evidence "$${STAGING_POST_DESTROY_EVIDENCE}"

destroy:
	PROVIDER=$(PROVIDER) ENV=$(ENV) ./scripts/destroy.sh $(DESTROY_ARGS)

backup-state:
	PROVIDER=$(PROVIDER) ENV=$(ENV) ./scripts/backup-tf-state.sh

restore-state:
	PROVIDER=$(PROVIDER) ENV=$(ENV) STATE_VERSION='$(subst ','',$(STATE_VERSION))' ./scripts/restore-tf-state.py

burn-check:
	PROVIDER=$(PROVIDER) ENV=$(ENV) ./scripts/burn-check.sh

diff-secrets:
	@test -f "$(SECRETS_FILE)" || { echo "missing $(SECRETS_FILE) — run 'make decrypt'"; exit 1; }
	PROVIDER=$(PROVIDER) ENV=$(ENV) SECRETS_FILE=$(SECRETS_FILE) ./scripts/diff-secrets.sh

emit-singbox:
	@test -n "$${CLIENT:-}" || { echo "CLIENT=<name> required"; exit 1; }
	@HOSTS="$(HOSTS)" COHORTS="$(COHORTS)" SOPS_FILE="$(SOPS_FILE)" SOPS_FILES="$(SOPS_FILES)" \
	  $(if $(and $(SOPS_FILES),$(filter file default undefined,$(origin SECRETS_FILE))),,VPN_SECRETS_FILE="$(SECRETS_FILE)") \
	  ./scripts/emit-singbox.sh "$${CLIENT}"

ifneq ($(filter emit-incy,$(MAKECMDGOALS)),)
override INCY_CLIENT_LITERAL := $(value CLIENT)
override INCY_OUTPUT_LITERAL := $(value OUTPUT)
export INCY_CLIENT_LITERAL INCY_OUTPUT_LITERAL
endif

emit-incy:
	@test -n "$${INCY_CLIENT_LITERAL}" && test -n "$${INCY_OUTPUT_LITERAL}" || { echo "usage: make emit-incy CLIENT=<name> OUTPUT=<new file in a 0700 directory>"; exit 1; }
	@HOSTS="$(HOSTS)" COHORTS="$(COHORTS)" SOPS_FILE="$(SOPS_FILE)" SOPS_FILES="$(SOPS_FILES)" \
	  $(if $(and $(SOPS_FILES),$(filter file default undefined,$(origin SECRETS_FILE))),,VPN_SECRETS_FILE="$(SECRETS_FILE)") \
	  ./scripts/emit-singbox.sh "$${INCY_CLIENT_LITERAL}" --incy-links "$${INCY_OUTPUT_LITERAL}"

ifneq ($(filter emit-incy-config,$(MAKECMDGOALS)),)
override INCY_RECIPIENT_LITERAL := $(value RECIPIENT)
override INCY_CONFIG_OUTPUT_LITERAL := $(value OUTPUT)
export INCY_RECIPIENT_LITERAL INCY_CONFIG_OUTPUT_LITERAL
endif

emit-incy-config:
	@test -n "$${INCY_RECIPIENT_LITERAL}" && test -n "$${INCY_CONFIG_OUTPUT_LITERAL}" || { echo "usage: make emit-incy-config RECIPIENT=<recipient.json> OUTPUT=<new file in a 0700 directory>"; exit 1; }
	@python3 scripts/incy_config.py "$${INCY_RECIPIENT_LITERAL}" "$${INCY_CONFIG_OUTPUT_LITERAL}"

emit-awg:
	@test -n "$${CLIENT:-}" || { echo "CLIENT=<name> required"; exit 1; }
	@SOPS_FILE="$(SOPS_FILE)" ./scripts/emit-awg.sh "$${CLIENT}"

emit-bundle:
	@test -n "$${CLIENT:-}" || { echo "CLIENT=<name> required"; exit 1; }
	@HOSTS="$(HOSTS)" COHORTS="$(COHORTS)" SOPS_FILE="$(SOPS_FILE)" SOPS_FILES="$(SOPS_FILES)" \
	  ./scripts/emit-bundle.sh "$${CLIENT}"

install-hooks:
	python3 -m pip install --require-hashes --no-deps -r requirements.txt
	pre-commit install
	pre-commit install --hook-type commit-msg

# Exact Caddy/forwardproxy composite; native tests never accept stock Caddy.
native-naive-build:
	./scripts/build-native-naive-test.sh

# Linux package producer; run through the local build gate when outside CI.
.PHONY: security-runtime-build
security-runtime-build:
	python3 scripts/build-security-runtimes.py --output "$(CURDIR)/.cache/security-runtime-artifacts"

# Real mtg release extraction and FakeTLS parser checks; no Telegram traffic.
.PHONY: test-mtg-native-compatibility
test-mtg-native-compatibility:
	python3 tests/native/mtg_compatibility.py

# Exact source-pinned AWG and checksum-pinned Hysteria parser fixtures.
.PHONY: native-transport-semantics-build
native-transport-semantics-build:
	TRANSPORT_NATIVE_ISOLATED=1 ./scripts/build-native-transport-semantics.sh

# Complete destination-boundary lane in an explicitly owned isolated Linux lab.
.PHONY: test-transport-destination-boundary
test-transport-destination-boundary:
	@test "$$(uname -s)" = Linux && test "$$(id -u)" = 0 && test "$${TRANSPORT_NATIVE_ISOLATED:-}" = 1 || { echo "destination-boundary tests require an owned isolated Linux root environment" >&2; exit 1; }
	env -u MAKELEVEL -u MAKEFLAGS -u MFLAGS -u MAKEOVERRIDES python3 -m pytest \
	  tests/unit/test_transport_egress_kernel_native.py \
	  tests/unit/test_transport_normalizer_native.py \
	  tests/unit/test_transport_frontend_boundary_native.py \
	  tests/unit/test_transport_classifier_boundary_native.py \
	  tests/unit/test_transport_warp_tun_native.py --fail-on-skip -v

.PHONY: test-four-transport-native
test-four-transport-native:
	python3 tests/native/transport_acceptance/runner.py

# Complete native consumer upgrade/rollback lane; no inventory or real credentials.
.PHONY: test-transport-runtime-acceptance
test-transport-runtime-acceptance:
	@test "$$(uname -s)" = Linux && test "$$(id -u)" = 0 && test "$${TRANSPORT_NATIVE_ISOLATED:-}" = 1 || { echo "runtime acceptance requires an owned isolated Linux root environment" >&2; exit 1; }
	env -u MAKELEVEL -u MAKEFLAGS -u MFLAGS -u MAKEOVERRIDES python3 -m pytest \
	  tests/unit/test_transport_runtime_acceptance_native.py --fail-on-skip --tb=short -v

# Separate disposable roots retain the foreign-authority refusal of the complete
# consumer transaction lab. CI requires this lane and its four-case target above.
# Endpoint contract cases run through their named target in the same native job.
.PHONY: test-awg-device-binding-runtime
test-awg-device-binding-runtime:
	@test "$$(uname -s)" = Linux && test "$$(id -u)" = 0 && test "$${TRANSPORT_NATIVE_ISOLATED:-}" = 1 || { echo "AWG binding tests require an owned isolated Linux root environment" >&2; exit 1; }
	env -u MAKELEVEL -u MAKEFLAGS -u MFLAGS -u MAKEOVERRIDES python3 -m pytest \
	  tests/unit/test_awg_device_binding_native.py --fail-on-skip -v

.PHONY: test-xhttp-delivery-matrix
test-xhttp-delivery-matrix: test-xhttp-endpoint-contract

.PHONY: test-xhttp-endpoint-contract
test-xhttp-endpoint-contract:
	@test "$$(uname -s)" = Linux && test "$$(id -u)" = 0 && test "$${TRANSPORT_NATIVE_ISOLATED:-}" = 1 || { echo "XHTTP endpoint tests require an owned isolated Linux root environment" >&2; exit 1; }
	env -u MAKELEVEL -u MAKEFLAGS -u MFLAGS -u MAKEOVERRIDES python3 -m pytest \
	  tests/unit/test_xhttp_endpoint_contract_native.py --fail-on-skip -v -s

.PHONY: test-awg-source-candidate
test-awg-source-candidate:
	python3 scripts/test-awg-source-candidate.py

.PHONY: test-awg-dualstack-runtime
test-awg-dualstack-runtime:
	@test "$$(uname -s)" = Linux && test "$$(id -u)" = 0 && test "$${TRANSPORT_NATIVE_ISOLATED:-}" = 1 || { echo "AWG dual-stack tests require an owned isolated Linux root environment" >&2; exit 1; }
	@set -eu; \
	  native_tmp=$$(mktemp -d /var/tmp/ripdpi-awg-native.XXXXXXXX); \
	  trap 'rm -rf "$$native_tmp"' EXIT; \
	  env -u MAKELEVEL -u MAKEFLAGS -u MFLAGS -u MAKEOVERRIDES python3 -m pytest \
	    tests/unit/test_awg_dualstack_native.py tests/unit/test_awg_activation_native.py \
	    --basetemp "$$native_tmp" --fail-on-skip -v -s

# These inputs are inherited environment data; recipe expansion never evaluates them.
.PHONY: verify-awg-dualstack-client-evidence
verify-awg-dualstack-client-evidence:
	@test -n "$${PEER_ROOT:-}" && test -n "$${AWG_CLIENT_EVIDENCE:-}" && test -n "$${AWG_CLIENT_NONCE:-}" && test -n "$${AWG_CLIENT_SOURCE_SHA:-}" || { echo "Set PEER_ROOT, AWG_CLIENT_EVIDENCE, AWG_CLIENT_NONCE and AWG_CLIENT_SOURCE_SHA in the environment" >&2; exit 1; }
	python3 "$${PEER_ROOT}/scripts/tests/validate-android-awg-interop.py" \
	  --evidence "$${AWG_CLIENT_EVIDENCE}" --nonce "$${AWG_CLIENT_NONCE}" --source-sha "$${AWG_CLIENT_SOURCE_SHA}"

# Local protocol completion uses only owned synthetic authorities. Each complete
# suite keeps its real Linux/systemd/TUN prerequisites and selected-skip refusal.
.PHONY: transport-native-acceptance test-topology-authenticated-probes test-xhttp-delivery-matrix
transport-native-acceptance:
	$(MAKE) test-native-runtime
	$(MAKE) test-awg-device-binding-runtime
	$(MAKE) test-awg-dualstack-runtime
	$(MAKE) test-hysteria-ech-runtime
	$(MAKE) test-topology-authenticated-probes
	$(MAKE) test-xhttp-delivery-matrix

# Run whole-route transactions in a fresh isolated systemd root, as in CI.
# They deliberately refuse pre-existing global consumer authority.
test-topology-authenticated-probes:
	@test "$$(uname -s)" = Linux && test "$$(id -u)" = 0 && test "$${TRANSPORT_NATIVE_ISOLATED:-}" = 1 || { echo "topology acceptance requires an owned isolated Linux root environment" >&2; exit 1; }
	env -u MAKELEVEL -u MAKEFLAGS -u MFLAGS -u MAKEOVERRIDES python3 -m pytest \
	  tests/unit/test_topology_authenticated_probes_native.py tests/unit/test_topology_awg_warm_native.py \
	  tests/unit/test_awg_device_binding_native.py \
	  tests/unit/test_watchdog_protocol_probe.py tests/unit/test_watchdog_templates.py \
	  tests/unit/test_smoke_test_cleanup.py tests/unit/test_runtime_audit_regressions.py \
	  tests/unit/test_transport_frontend_boundary_native.py tests/unit/test_reality_target_validation_native.py \
	  tests/unit/test_smoke_protocol_native.py tests/unit/test_transport_logrotate_native.py \
	  tests/unit/test_hysteria_hopping_retirement_native.py --fail-on-skip -v

test-xhttp-delivery-matrix:
	@test "$$(uname -s)" = Linux && test "$$(id -u)" = 0 && test "$${TRANSPORT_NATIVE_ISOLATED:-}" = 1 || { echo "XHTTP delivery requires an owned isolated Linux root environment" >&2; exit 1; }
	env -u MAKELEVEL -u MAKEFLAGS -u MFLAGS -u MAKEOVERRIDES python3 -m pytest \
	  tests/unit/test_xhttp_delivery_matrix_native.py --fail-on-skip -v -s

# CI runs this goal as two disjoint measured groups (NATIVE_RUNTIME_GROUP=1|2);
# unset runs the complete suite.
test-native-runtime:
	@test "$$(uname -s)" = Linux && test "$$(id -u)" = 0 || { echo "native runtime tests require a disposable Linux root environment" >&2; exit 1; }
	@case "$${NATIVE_RUNTIME_GROUP:-}" in ''|1|2) ;; *) echo "NATIVE_RUNTIME_GROUP must be empty, 1 or 2" >&2; exit 2 ;; esac
	env -u MAKELEVEL -u MAKEFLAGS -u MFLAGS -u MAKEOVERRIDES python3 -m pytest tests/unit/ -m native_runtime \
	  $${NATIVE_RUNTIME_GROUP:+--splits 2 --group "$$NATIVE_RUNTIME_GROUP" --splitting-algorithm least_duration --durations-path tests/native/native-runtime-durations.json} \
	  --ignore=tests/unit/test_transport_runtime_acceptance_native.py \
	  --ignore=tests/unit/test_topology_authenticated_probes_native.py \
	  --ignore=tests/unit/test_topology_awg_warm_native.py \
	  --ignore=tests/unit/test_xhttp_endpoint_contract_native.py \
	  --ignore=tests/unit/test_awg_device_binding_native.py \
	  --ignore=tests/unit/test_hysteria_ech_native.py \
	  --ignore=tests/unit/test_xhttp_delivery_matrix_native.py \
	  --ignore=tests/unit/test_validate_reality_target_native.py \
	  --ignore=tests/unit/test_awg_dualstack_native.py \
	  --ignore=tests/unit/test_awg_activation_native.py --fail-on-skip -v

test-probe-matrix-mtproto:
	cd tools/probe-matrix-mtproto && go test -mod=readonly -count=1 -v -timeout=2m -p=2 ./...

# Tests invoke operator Make targets and parse their stdout as JSON. Do not
# inherit recursive Make directory chatter, overrides or jobserver descriptors.
# PYTEST_WORKERS sets the pytest-xdist worker count; each test file stays on one worker.
PYTEST_WORKERS ?= auto

test-unit:
	env -u MAKELEVEL -u MAKEFLAGS -u MFLAGS -u MAKEOVERRIDES python3 -m pytest tests/unit/ scripts/tests/ -m "not native_runtime" --fail-on-skip -q -n "$(PYTEST_WORKERS)" --dist loadfile

# Refresh measured balancing data with a complete portable suite run.
test-unit-profile:
	mkdir -p .pytest-shards
	env -u MAKELEVEL -u MAKEFLAGS -u MFLAGS -u MAKEOVERRIDES python3 -m pytest tests/unit/ scripts/tests/ -m "not native_runtime" --fail-on-skip -q --store-durations --clean-durations --durations-path .pytest-shards/durations.json
	python3 -c 'import gzip; from pathlib import Path; Path("tests/pytest-durations.json.gz").write_bytes(gzip.compress(Path(".pytest-shards/durations.json").read_bytes(), mtime=0))'

# Each CI runner executes one group against the same immutable duration seed.
test-unit-shard:
	@case "$${PYTEST_GROUP:-}" in 1|2|3|4) ;; *) echo "PYTEST_GROUP must be 1, 2, 3 or 4" >&2; exit 2 ;; esac
	mkdir -p .pytest-shards
	python3 -c 'import gzip; from pathlib import Path; Path(".pytest-shards/durations.json").write_bytes(gzip.decompress(Path("tests/pytest-durations.json.gz").read_bytes()))'
	env -u MAKELEVEL -u MAKEFLAGS -u MFLAGS -u MAKEOVERRIDES python3 -m pytest tests/unit/ scripts/tests/ -m "not native_runtime" --fail-on-skip -q --splits 4 --group "$$PYTEST_GROUP" --splitting-algorithm least_duration --durations-path .pytest-shards/durations.json --store-durations --clean-durations --shard-report .pytest-shards/report.json -o faulthandler_timeout=120 -n "$(PYTEST_WORKERS)" --dist loadfile

snapshot-check:
	python3 scripts/render-snapshots.py

snapshot-update:
	python3 scripts/render-snapshots.py --update

# Values reach the script through the environment, never the recipe's shell text.
PUBLIC_SITE_BUNDLE ?= $(if $(PUBLIC_SITE_DIR),$(PUBLIC_SITE_DIR)/bundle)
public-site-new public-site-build public-site-check public-site-status: export PUBLIC_SITE_URL := $(PUBLIC_SITE_URL)
public-site-new public-site-build public-site-check public-site-status: export PUBLIC_SITE_DIR := $(PUBLIC_SITE_DIR)
public-site-new public-site-build public-site-check public-site-status: export PUBLIC_SITE_BUNDLE := $(PUBLIC_SITE_BUNDLE)
public-site-new: export PUBLIC_SITE_NAME := $(PUBLIC_SITE_NAME)
public-site-new: export PUBLIC_SITE_SUBJECT := $(PUBLIC_SITE_SUBJECT)
public-site-check: export PUBLIC_SITE_PEERS := $(PUBLIC_SITE_PEERS)
public-site-new:
	@python3 scripts/public_site.py new --dir "$$PUBLIC_SITE_DIR" --url "$$PUBLIC_SITE_URL" --name "$$PUBLIC_SITE_NAME" --subject "$$PUBLIC_SITE_SUBJECT"

public-site-build:
	@python3 scripts/public_site.py build --dir "$$PUBLIC_SITE_DIR" --out "$$PUBLIC_SITE_BUNDLE"

public-site-check:
	@set --; for peer in $$PUBLIC_SITE_PEERS; do set -- "$$@" --peer "$$peer"; done; \
	python3 scripts/public_site.py check --bundle "$$PUBLIC_SITE_BUNDLE" --url "$$PUBLIC_SITE_URL" "$$@"

public-site-status:
	@python3 scripts/public_site.py status --bundle "$$PUBLIC_SITE_BUNDLE"

validate-secrets:
	@if [ -f "$(SECRETS_FILE)" ]; then \
	  python3 scripts/validate-secrets.py $(SECRETS_FILE) --strict --environment "$(ENV)"; \
	else \
	  python3 scripts/validate-secrets.py; \
	fi

# Validate a RIPDPI bundle's ripdpi object against contract/ripdpi-bundle.schema.json
# (the cross-repo contract with the Android client). BUNDLE=<file> to check a real
# emitted bundle; defaults to the committed contract/ripdpi-bundle.example.json.
validate-bundle:
	python3 scripts/validate-bundle.py $(BUNDLE)

actionlint-check:
	@command -v actionlint >/dev/null 2>&1 || { echo "missing: actionlint" >&2; exit 1; }
	actionlint

zizmor-check:
	@command -v zizmor >/dev/null 2>&1 || { echo "missing: zizmor $(ZIZMOR_VERSION) (run: mise install)" >&2; exit 1; }
	@test "$$(zizmor --version)" = "zizmor $(ZIZMOR_VERSION)" || { echo "zizmor $(ZIZMOR_VERSION) required (run: mise install)" >&2; exit 1; }
	@case "$${ZIZMOR_FORMAT:-plain}" in \
	  plain|github) ;; \
	  *) echo "ZIZMOR_FORMAT must be plain or github (SARIF does not fail on findings)" >&2; exit 1 ;; \
	esac
	zizmor --offline --strict-collection --no-config --persona=regular \
	  --format="$${ZIZMOR_FORMAT:-plain}" \
	  --collect=workflows --collect=actions --collect=dependabot --collect=pre-commit \
	  .github .pre-commit-config.yaml

zizmor-test:
	python3 tests/zizmor_gate_runtime.py

cloud-init-schema:
	@set -eu; \
	  rendered="$$(mktemp -t cloud-init.rendered.XXXXXX)"; \
	  trap 'rm -f "$$rendered"' 0; \
	  python3 scripts/render-cloud-init-ci.py > "$$rendered"; \
	  if command -v cloud-init >/dev/null 2>&1; then \
	    cloud-init schema --config-file "$$rendered"; \
	  elif command -v docker >/dev/null 2>&1; then \
	    python3 scripts/cloud-init-schema-container.py \
	      --image "$(CLOUD_INIT_IMAGE)" --config "$$rendered" --timeout 240; \
	  else \
	    echo "missing: cloud-init (or docker fallback)" >&2; \
	    exit 1; \
	  fi

tf-test: terraform-init
	@for root in $(TF_PROVIDER_ROOTS) $(TF_OPS_ROOTS); do \
	  echo "== tofu test: $$root =="; \
	  $(TF_VALIDATION_ENV) TF_VAR_plan_backend_scope=offline-test TF_VAR_state_passphrase=$(TF_TEST_STATE_PASSPHRASE) tofu -chdir="$$root" test || exit 1; \
	done
	python3 -m pytest -q tests/unit/test_provider_bootstrap_lifecycle.py -m native_runtime --fail-on-skip

tf-policy-verify:
	@command -v conftest >/dev/null 2>&1 || { echo "missing: conftest (see mise.toml)" >&2; exit 1; }
	conftest verify --rego-version v0 -p terraform/policy/

tf-conftest:
	@command -v conftest >/dev/null 2>&1 || { echo "missing: conftest" >&2; exit 1; }
	@./scripts/tf-policy-test.sh -p "$(PROVIDER)" -e "$(ENV)"

yamllint-check:
	@command -v yamllint >/dev/null 2>&1 || { echo "missing: yamllint" >&2; exit 1; }
	yamllint -c .yamllint.yml .

shellcheck:
	@command -v shellcheck >/dev/null 2>&1 || { echo "missing: shellcheck" >&2; exit 1; }
	shellcheck -s bash -S warning scripts/*.sh terraform/exception/*/*.sh

vpnd-dependency-check:
	python3 -m pip_audit --require-hashes --no-deps --disable-pip -r vpnd/requirements.txt
	python3 scripts/check-vpnd-dependencies.py

vpnd-package-check:
	python3 scripts/check-vpnd-package.py

# Parity reads the results vpnd-test writes, so it runs after vpnd-test even under make -j.
vpnd-parity-check: vpnd-test
	python3 scripts/check-vpnd-test-transfer.py

vpnd-lint:
	python3 -m ruff check vpnd/src/vpnd vpnd/tests scripts/vpnd-cli.py scripts/build-vpnd-package.py scripts/check-vpnd-package.py scripts/check-vpnd-test-transfer.py scripts/install-vpnd.py scripts/vpnd-sbom.py scripts/check-vpnd-dependencies.py scripts/check-vpnd-mutation-results.py scripts/prepare-vpnd-mutation-tree.py
	python3 -m mypy --config-file vpnd/pyproject.toml vpnd/src/vpnd

# Python outside vpnd: operator scripts, role files deployed to nodes and Molecule helpers.
# Only error classes: pyflakes (F), syntax (E9) and Pylint errors (PLE). F541 (an
# f-string without placeholders) is style. --isolated keeps every config file out,
# so these flags are the whole rule set.
python-lint:
	python3 -m ruff check --isolated --target-version py312 --select F,E9,PLE --ignore F541 \
	  scripts ansible/roles terraform/shared tools pyinfra


task-tools:
	npm ci --prefix tools/tasking --ignore-scripts

task-check:
	OPENSPEC_TELEMETRY=0 ./taskctl validate

task-list:
	OPENSPEC_TELEMETRY=0 ./taskctl list

task-ready:
	OPENSPEC_TELEMETRY=0 ./taskctl ready

task-graph:
	OPENSPEC_TELEMETRY=0 ./taskctl graph

task-federation:
	@test -n "$(PEER_ROOT)" || { echo "PEER_ROOT=<RIPDPI checkout> required" >&2; exit 1; }
	OPENSPEC_TELEMETRY=0 ./taskctl federation validate --peer-root "$(PEER_ROOT)"

# Portable pre-PR bundle for operators. Mirrors portable required CI jobs that can run
# without provider credentials, GitHub services, or Molecule containers.
# Native Linux runtime coverage is a separate required CI lane.
# `make check` adds validate (fmt, gitleaks, ansible-lint). Missing local
# tooling is a failure rather than a misleading green gate.
.PHONY: liveness-profile-check
liveness-profile-check:
	python3 scripts/check-liveness-profile-compatibility.py --sing-box-version 1.14.3 --xray-version 26.10.31

# Independent checks are prerequisites, so `make -j N ci-fast` (or `check`) runs them in parallel.
ci-fast: test-probe-matrix-mtproto actionlint-check zizmor-check zizmor-test cloud-init-schema \
  tf-test tf-policy-verify yamllint-check shellcheck vpnd-dependency-check vpnd-package-check \
  ci-fast-scripts ansible-syntax-check liveness-profile-check promtool-check test-unit bats-test \
  vpnd-lint python-lint vpnd-test vpnd-parity-check
	@echo "ci-fast: OK"

.PHONY: ci-fast-scripts promtool-check
ci-fast-scripts:
	@echo "== render check =="; python3 scripts/check-templates-render.py
	@echo "== AmneziaWG arm64 version floor =="; python3 scripts/check-amneziawg-arm64-version-floor.py
	@echo "== Xray breaking-change guard =="; python3 scripts/check-xray-breaking-changes.py
	@echo "== secrets coverage =="; python3 scripts/check-secrets-coverage.py
	@echo "== deploy-profile tier guard =="; python3 scripts/check-deploy-profile.py
	@echo "== snapshot diff =="; python3 scripts/render-snapshots.py
	@echo "== schema validation =="; python3 scripts/validate-secrets.py
	@echo "== bundle contract =="; python3 scripts/validate-bundle.py

promtool-check:
	@command -v promtool >/dev/null 2>&1 || { echo "missing: promtool $(PROMTOOL_VERSION) (run: mise install)" >&2; exit 1; }
	@promtool --version 2>&1 | grep -F "version $(PROMTOOL_VERSION)" >/dev/null || { echo "promtool $(PROMTOOL_VERSION) required (run: mise install)" >&2; exit 1; }

# Union gate: task contract, everything in validate, everything in ci-fast.
# ci-fast's test-unit already runs the docs guards (test_docs_index.py,
# test_docs_reference.py), so docs-check stays a standalone docs-only target.
# Run it once before handing off a change that spans layers or touches schemas,
# secrets handling, CI or shared scripts; a narrower target covers other changes.
check: task-check validate ci-fast  ## Full local gate: task contract + validate + ci-fast

# Regenerate the documentation pages that mirror code: the Make target
# reference, the vpnd command reference and the machine-readable docs index.
docs-reference:
	python3 scripts/docs-reference.py

# Documentation guards: generated pages are current, every page is indexed,
# status lines and file names conform, relative links resolve.
docs-check:
	@echo "== generated references =="; python3 scripts/docs-reference.py --check
	@echo "== docs index and links =="; env -u MAKELEVEL -u MAKEFLAGS -u MFLAGS -u MAKEOVERRIDES python3 -m pytest tests/unit/test_docs_index.py tests/unit/test_docs_reference.py --fail-on-skip -q

molecule-test:
	@test -n "$(ROLE)" || { echo "ROLE=<role-name> required (e.g. baseline, firewall, xray)"; exit 1; }
	cd $(ANSIBLE_DIR)/roles/$(ROLE) && molecule test

molecule-full-stack:
	cd $(ANSIBLE_DIR) && molecule -c molecule/full-stack/molecule.yml test -s full-stack

smoke-test: require-inventory
	@test -f "$(SECRETS_FILE)" || { echo "missing $(SECRETS_FILE) — run 'make decrypt'"; exit 1; }
	env -u ANSIBLE_SKIP_TAGS -u ANSIBLE_RUN_TAGS ENV=$(ENV) VPN_SECRETS_FILE=$(SECRETS_FILE) \
	ansible-playbook $(ANSIBLE_DIR)/playbooks/smoke-test.yml \
	  $(if $(strip $(ANSIBLE_LIMIT)),--limit "$(ANSIBLE_LIMIT)")

validate-target:
	SOPS_FILE=$(SOPS_FILE) ENV=$(ENV) ./scripts/validate-reality-target.sh

# Off-node DNS-01 reissue of the self-steal pair. Values come through the
# canonical decrypt/clean gate; VULTR_API_KEY must come from an approved
# loader such as `sops exec-env`. Deploying the new document stays reviewed.
SELF_STEAL_RENEWAL_DIR ?= $(HOME)/.local/state/vpn-deploy/self-steal-renewal
renew-self-steal-cert:
	@test -n "$(SELF_STEAL_SOPS_FILE)" || { echo "usage: VULTR_API_KEY from an approved loader; make renew-self-steal-cert SELF_STEAL_SOPS_FILE=<P0 SOPS>"; exit 1; }
	@# One plaintext path per invocation, so overlapping runs never read or remove each other's input.
	@set -eu; secrets="$(RUNTIME_DIR)/vpn-self-steal-renewal-$$$$.secrets.yaml"; \
	  trap '$(MAKE) --no-print-directory clean SECRETS_FILE="'"$$secrets"'" >/dev/null' EXIT; \
	  trap 'exit 130' INT; trap 'exit 143' TERM; \
	  $(MAKE) --no-print-directory decrypt SOPS_FILE="$(SELF_STEAL_SOPS_FILE)" SECRETS_FILE="$$secrets" >/dev/null; \
	  VPN_SECRETS_FILE="$$secrets" python3 ./scripts/renew-self-steal-cert.py \
	    --sops-file "$(SELF_STEAL_SOPS_FILE)" --lego-path "$(SELF_STEAL_RENEWAL_DIR)/lego"

monitor-reality-target:
	@test -n "$(VANTAGE)" || { echo "usage: make monitor-reality-target VANTAGE=<technical-filtered-label> [ACCEPT_BASELINE=1]"; exit 1; }
	SOPS_FILE=$(SOPS_FILE) ENV=$(ENV) ./scripts/monitor-reality-target.sh \
	  $(if $(filter 1 yes true,$(ACCEPT_BASELINE)),--accept-baseline)

# Run this from the FILTERED vantage — it decides which SNI variant survives.
# EXIT_IP=<vps-ip> make probe-sni-survival   (VANTAGE defaults to "filtered")
probe-sni-survival:
	@test -n "$(EXIT_IP)" || { echo "set EXIT_IP=<vps-ip> — run this from a filtered vantage"; exit 1; }
	@test -f "$(SECRETS_FILE)" || { echo "missing $(SECRETS_FILE) — run 'make decrypt'"; exit 1; }
	VANTAGE="$${VANTAGE:-filtered}" ./scripts/probe-sni-survival.sh "$(EXIT_IP)" --secrets "$(SECRETS_FILE)"

bootstrap-secrets:
	@test -z "$${CLIENTS:-}" || { echo "Enroll devices separately with scripts/new-client.sh"; exit 1; }
	@test -n "$(TARGET)$(SERVER_NAME)" || { \
	  echo "usage: make bootstrap-secrets TARGET=mirror.example.com:443 SERVER_NAME=mirror.example.com"; \
	  echo "  optional: ENV=prod XHTTP_HOST=vpn.example.com XHTTP_PORT=8443"; \
	  exit 1; }
	./scripts/bootstrap-secrets.sh \
	  $(if $(ENV),--env $(ENV)) \
	  --target $(TARGET) --server-name $(SERVER_NAME) \
	  $(if $(XHTTP_HOST),--xhttp-host $(XHTTP_HOST)) \
	  --xhttp-port "$${BOOTSTRAP_XHTTP_PORT_LITERAL:-8443}"

spot-check-secrets:
	@test -f "$(SECRETS_FILE)" || { echo "missing $(SECRETS_FILE) — run 'make decrypt'"; exit 1; }
	VPN_SECRETS_FILE=$(SECRETS_FILE) python3 ./scripts/spot-check-secrets.py

probe-asn:
	@test -n "$${HOST:-}" || { echo "usage: make probe-asn HOST=mirror.example.com"; exit 1; }
	./scripts/probe-asn.sh "$${HOST}"

# Credential-free: HOSTS and COHORTS reach the checks through the environment, not through recipe shell text.
hoster-placement-check transport-activation-check: export HOSTS := $(value HOSTS)
hoster-placement-check transport-activation-check: export COHORTS := $(value COHORTS)
hoster-placement-check:
	python3 scripts/check-hoster-placement.py

transport-activation-check:
	python3 scripts/check-transport-activation.py $(if $(CONFIG_ONLY),--config-only)

# Direct control probe invoked once per matrix tick.
probe-matrix-control:
	@if test -n "$(MATRIX_CONFIG)"; then python3 ./scripts/probe-matrix-driver.py control --config "$(MATRIX_CONFIG)"; else printf '%s\n' '{"verdict":"error","rtt_ms":null,"error_kind":"request-invalid"}'; fi

probe-matrix-tools:
	@mkdir -p "$(RUNTIME_DIR)/probe-matrix/bin"
	@cd tools/probe-matrix-mtproto && CGO_ENABLED=0 go build -trimpath -o "$(RUNTIME_DIR)/probe-matrix/bin/probe-matrix-mtproto" .

emit-probe-matrix-profile:
	@test -n "$(TARGET_ID)" -a -n "$(PROFILE_OUTPUT)" -a -n "$(PROFILE_VARS)" || { echo "usage: make emit-probe-matrix-profile TARGET_ID=... PROFILE_OUTPUT=... PROFILE_VARS=/absolute/host-vars.yml"; exit 1; }
	@test -f "$(SECRETS_FILE)" || { echo "missing $(SECRETS_FILE) — run make decrypt"; exit 1; }
	@endpoint="$$(PROVIDER="$(PROVIDER)" ENV="$(ENV)" $(TF_ENV) output -raw service_ipv4)"; \
	python3 ./scripts/emit-probe-matrix-profile.py --target-id "$(TARGET_ID)" --endpoint "$$endpoint" --vars-file "$(PROFILE_VARS)" --secrets-file "$(SECRETS_FILE)" --output "$(PROFILE_OUTPUT)"

# Per-cell probe invoked by `vpnd probe-matrix`. Emits one JSON line on stdout.
probe-matrix-cell:
	@if test -n "$(MATRIX_CONFIG)" -a -n "$(TARGET_ID)" -a -n "$(PROTOCOL)" -a -n "$(CONTROL_VERDICT)"; then MATRIX_CONFIG="$(MATRIX_CONFIG)" TARGET_ID="$(TARGET_ID)" PROTOCOL="$(PROTOCOL)" CONTROL_VERDICT="$(CONTROL_VERDICT)" ./scripts/probe-matrix-cell.sh; else printf '%s\n' '{"verdict":"error","rtt_ms":null,"error_kind":"request-invalid"}'; fi


snell-refinement:
	@test -n "$(BUNDLE)" -a -n "$(CONFIG)" -a -n "$(VANTAGE)" || { echo "usage: make snell-refinement BUNDLE=sing-box.json CONFIG=snell-refinement.yaml VANTAGE=technical-id"; exit 1; }
	python3 ./scripts/snell-refinement.py --bundle "$(BUNDLE)" --config "$(CONFIG)" --vantage "$(VANTAGE)" --state-dir "$${XDG_STATE_HOME:-$${HOME}/.local/state}/vpn-deploy/snell-refinement"

ifneq ($(filter emit-qr,$(MAKECMDGOALS)),)
override QR_CLIENT_LITERAL := $(value CLIENT)
override QR_TYPE_LITERAL := $(value TYPE)
override QR_OUT_LITERAL := $(value OUT)
export QR_CLIENT_LITERAL QR_TYPE_LITERAL QR_OUT_LITERAL
endif

emit-qr:
	@test -n "$${QR_CLIENT_LITERAL}" || { echo "usage: make emit-qr CLIENT=phone [TYPE=singbox|uri] [OUT=phone.png]"; exit 1; }
	HOSTS="$(HOSTS)" COHORTS="$(COHORTS)" SOPS_FILE="$(SOPS_FILE)" SOPS_FILES="$(SOPS_FILES)" \
	./scripts/emit-qr.sh "$${QR_CLIENT_LITERAL}" \
	  --type "$${QR_TYPE_LITERAL:-singbox}" --out "$${QR_OUT_LITERAL}"

check-certs:
	@test -f "$(SECRETS_FILE)" || { echo "missing $(SECRETS_FILE) — run 'make decrypt'"; exit 1; }
	VPN_SECRETS_FILE=$(SECRETS_FILE) VPN_CERT_COHORTS="$(COHORTS)" \
	VPN_CERT_INVENTORY="$(ANSIBLE_INVENTORY)" VPN_CERT_LIMIT="$(ANSIBLE_LIMIT)" \
	  VPN_CERT_EXTRA_VARS_FILE="$(ANSIBLE_EXTRA_VARS_FILE)" ./scripts/check-certs.sh

audit-permissions:
	./scripts/audit-permissions.sh

asn-drift:
	PROVIDER=$(PROVIDER) ENV=$(ENV) ./scripts/asn-drift.sh

check-ip-reputation:
	PROVIDER=$(PROVIDER) ENV=$(ENV) ./scripts/check-ip-reputation.sh

issue-bootstrap:
	@test -n "$${CLIENT:-}" || { echo "usage: make issue-bootstrap CLIENT=phone"; exit 1; }
	HOSTS="$(HOSTS)" COHORTS="$(COHORTS)" SOPS_FILE="$(SOPS_FILE)" SOPS_FILES="$(SOPS_FILES)" \
	./scripts/issue-bootstrap.sh "$${CLIENT}"

naive-issue naive-revoke:
	@test -n "$${NAIVE_CLIENT_LITERAL:-}" && test -n "$${NAIVE_SOPS_FILE_LITERAL:-}" || { echo "usage: make $@ CLIENT=phone SOPS_FILE=…"; exit 1; }
	python3 scripts/naive-client.py $(patsubst naive-%,%,$@) "$${NAIVE_CLIENT_LITERAL}" --file "$${NAIVE_SOPS_FILE_LITERAL}"

naive-readout:
	@test -n "$${NAIVE_CLIENT_LITERAL:-}" && test -n "$${NAIVE_SOPS_FILE_LITERAL:-}" && test -n "$${NAIVE_OUTPUT_LITERAL:-}" || { echo "usage: make naive-readout CLIENT=phone SOPS_FILE=… OUTPUT=<new private file>"; exit 1; }
	python3 scripts/naive-client.py readout "$${NAIVE_CLIENT_LITERAL}" --file "$${NAIVE_SOPS_FILE_LITERAL}" --output "$${NAIVE_OUTPUT_LITERAL}"

issue-sub-token:
	@test -n "$${CLIENT:-}" || { echo "usage: make issue-sub-token CLIENT=phone [FORMAT=singbox|ripdpi] [EXPIRES=YYYY-MM-DD] [QR=1]"; exit 1; }
	HOSTS="$(HOSTS)" COHORTS="$(COHORTS)" SOPS_FILE="$(SOPS_FILE)" SOPS_FILES="$(SOPS_FILES)" \
	./scripts/issue-sub-token.sh "$${CLIENT}" \
	  $(if $(FORMAT),--format $(FORMAT)) \
	  $(if $(EXPIRES),--expires $(EXPIRES)) \
	  $(if $(filter 1 yes true,$(QR)),--qr)

sub-reads:
	PROVIDER=$(PROVIDER) ENV=$(ENV) ./scripts/sub-reads.sh \
	  $(if $(SINCE),--since $(SINCE)) \
	  $(if $(ROUTE),--route $(ROUTE)) \
	  $(if $(LIMIT),--limit $(LIMIT))

client-drift:
	@test -n "$${CLIENT:-}" || { echo "usage: make client-drift CLIENT=phone"; exit 1; }
	SOPS_FILE="$(SOPS_FILE)" SOPS_FILES="$(SOPS_FILES)" ENV=$(ENV) \
	./scripts/client-drift.py -- "$${CLIENT}"

test-tls-policing:
	@test -n "$(HOST)" || { echo "usage: make test-tls-policing HOST=vpn.example.com [STEPS=1,4,8,12,16,24]"; exit 1; }
	./scripts/test-tls-policing.sh --host $(HOST) \
	  $(if $(PORT),--port $(PORT)) \
	  $(if $(STEPS),--steps $(STEPS))

fleet-status:
	./scripts/fleet-status.sh

.PHONY: inspect
inspect:
	python3 scripts/fleet-inspect.py

drift-since-tag:
	PROVIDER=$(PROVIDER) ENV=$(ENV) VPN_SECRETS_FILE=$(SECRETS_FILE) \
	  ./scripts/drift-since-tag.sh

fleet-rotate:
	@test -n "$${PLAN:-}" || { echo "usage: make fleet-rotate PLAN=~/.config/vpn-provision/fleet.yaml [RESUME=1] [DRY_RUN=1]"; exit 1; }
	./scripts/fleet-rotate.sh --plan "$${PLAN}" \
	  $(if $(filter 1 yes true,$(RESUME)),--resume) \
	  $(if $(filter 1 yes true,$(DRY_RUN)),--dry-run)

# BLUE_ENV names the live source environment and falls back to ENV. An explicit
# ENV that selects another environment refuses instead of silently winning.
blue_env = $(or $(BLUE_ENV),$(ENV))
define require-blue-env
@if [ -n "$(BLUE_ENV)" ] && [ -n "$(filter command line environment,$(origin ENV))" ] && [ "$(BLUE_ENV)" != "$(ENV)" ]; then \
  echo "BLUE_ENV and ENV select different environments; set only one" >&2; exit 1; fi
endef

watch-spare:
	$(require-blue-env)
	PROVIDER=$(PROVIDER) BLUE_ENV=$(blue_env) LIVENESS_CONFIG="$(LIVENESS_CONFIG)" ./scripts/warm-spare-watcher.sh

promote-spare:
	@test -n "$(OTP)" || { echo "usage: make promote-spare OTP=<value>"; exit 1; }
	$(require-blue-env)
	PROVIDER=$(PROVIDER) BLUE_ENV=$(blue_env) LIVENESS_CONFIG="$(LIVENESS_CONFIG)" ./scripts/promote-spare.sh $(OTP)

protocol-liveness:
	@test -n "$(LIVENESS_CONFIG)" || { echo "usage: make protocol-liveness LIVENESS_CONFIG=~/.config/vpn-provision/liveness.yaml"; exit 1; }
	python3 ./scripts/protocol-liveness.py --config "$(LIVENESS_CONFIG)"

monitor-protocol-liveness:
	@test -n "$(LIVENESS_CONFIG)" || { echo "usage: make monitor-protocol-liveness LIVENESS_CONFIG=~/.config/vpn-provision/liveness.yaml"; exit 1; }
	SOPS_FILE="$(SOPS_FILE)" python3 ./scripts/monitor-protocol-liveness.py --config "$(LIVENESS_CONFIG)"

install-liveness-sentinel:
	@test -n "$(LIVENESS_CONFIG)" -a -n "$(SENTINEL)" -a -n "$(CLIENT)" || { echo "usage: make install-liveness-sentinel LIVENESS_CONFIG=… SENTINEL=… CLIENT=…"; exit 1; }
	@HOSTS="$(HOSTS)" COHORTS="$(COHORTS)" SOPS_FILE="$(SOPS_FILE)" SOPS_FILES="$(SOPS_FILES)" \
	  ./scripts/install-liveness-sentinel.sh --config "$(LIVENESS_CONFIG)" --sentinel "$(SENTINEL)" --client "$(CLIENT)" --awg-private-key-stdin

ifneq ($(filter $(_DISPOSABLE_LIVENESS_GOALS),$(MAKECMDGOALS)),)
export EXECUTOR_PROFILE EXECUTOR_MANIFEST EXECUTOR_RECEIPT RUNTIME_WORK_DIR STAGING_TRUST_ANCHOR EXECUTOR_BINDING STAGING_CLEANUP_MANIFEST STAGING_POST_DESTROY_EVIDENCE DEONBOARD_EVIDENCE BOUND_CLEANUP_MANIFEST REISSUED_CLEANUP_MANIFEST LIVENESS_CONFIG LIVENESS_SENTINEL_REGISTRY SENTINEL CLIENT SOPS_FILE
unexport HOSTS COHORTS SOPS_FILES ANSIBLE_LIMIT ANSIBLE_EXTRA_VARS_FILE DESTROY_ARGS
endif

prepare-disposable-liveness:
	@test -n "$${EXECUTOR_PROFILE}" -a -n "$${EXECUTOR_MANIFEST}" || { echo "usage: make prepare-disposable-liveness EXECUTOR_PROFILE=… EXECUTOR_MANIFEST=…"; exit 1; }
	@build-gate -- python3 ./scripts/disposable_liveness_executor.py prepare \
	  --profile "$${EXECUTOR_PROFILE}" \
	  --manifest "$${EXECUTOR_MANIFEST}" \
	  --ttl-seconds 21600

provision-disposable-liveness-runtime:
	@test -n "$${EXECUTOR_MANIFEST}" -a -n "$${RUNTIME_WORK_DIR}" || { echo "usage: make provision-disposable-liveness-runtime EXECUTOR_MANIFEST=… RUNTIME_WORK_DIR=… [STAGING_TRUST_ANCHOR=…]"; exit 1; }
	@python3 ./scripts/provision-disposable-liveness-runtime.py \
	  --manifest "$${EXECUTOR_MANIFEST}" \
	  --work-dir "$${RUNTIME_WORK_DIR}" \
	  $${STAGING_TRUST_ANCHOR:+--trust-anchor "$${STAGING_TRUST_ANCHOR}"}

install-disposable-liveness-sentinel: export HOSTS := $(HOSTS)
install-disposable-liveness-sentinel: export COHORTS := $(COHORTS)
install-disposable-liveness-sentinel:
	@test -n "$${LIVENESS_CONFIG}" -a -n "$${SENTINEL}" -a -n "$${CLIENT}" \
	  -a -n "$${EXECUTOR_MANIFEST}" -a -n "$${EXECUTOR_BINDING}" \
	  -a -n "$${STAGING_CLEANUP_MANIFEST}" -a -n "$${HOSTS}" -a -n "$${COHORTS}" || { echo "usage: make install-disposable-liveness-sentinel LIVENESS_CONFIG=… SENTINEL=… CLIENT=… EXECUTOR_MANIFEST=… EXECUTOR_BINDING=… STAGING_CLEANUP_MANIFEST=… HOSTS=… COHORTS=…"; exit 1; }
	@python3 ./scripts/install_liveness_sentinel.py \
	  --config "$${LIVENESS_CONFIG}" \
	  --sentinel "$${SENTINEL}" \
	  --client "$${CLIENT}" \
	  --awg-private-key-stdin \
	  --executor-manifest "$${EXECUTOR_MANIFEST}" \
	  --executor-binding "$${EXECUTOR_BINDING}" \
	  --cleanup-manifest "$${STAGING_CLEANUP_MANIFEST}"

protocol-liveness-disposable:
	@test -n "$${LIVENESS_CONFIG}" -a -n "$${EXECUTOR_MANIFEST}" -a -n "$${EXECUTOR_BINDING}" || { echo "usage: make protocol-liveness-disposable LIVENESS_CONFIG=… EXECUTOR_MANIFEST=… EXECUTOR_BINDING=…"; exit 1; }
	@python3 ./scripts/protocol-liveness.py \
	  --config "$${LIVENESS_CONFIG}" \
	  --executor-manifest "$${EXECUTOR_MANIFEST}" \
	  --executor-binding "$${EXECUTOR_BINDING}"

deonboard-disposable-liveness:
	@test -n "$${EXECUTOR_MANIFEST}" -a -n "$${EXECUTOR_BINDING}" \
	  -a -n "$${STAGING_POST_DESTROY_EVIDENCE}" -a -n "$${LIVENESS_SENTINEL_REGISTRY}" \
	  -a -n "$${LIVENESS_CONFIG}" -a -n "$${SOPS_FILE}" -a -n "$${DEONBOARD_EVIDENCE}" || { echo "usage: make deonboard-disposable-liveness EXECUTOR_MANIFEST=… EXECUTOR_BINDING=… STAGING_POST_DESTROY_EVIDENCE=… LIVENESS_SENTINEL_REGISTRY=… LIVENESS_CONFIG=… SOPS_FILE=… DEONBOARD_EVIDENCE=…"; exit 1; }
	@build-gate -- python3 ./scripts/disposable_liveness_executor.py deonboard \
	  --binding "$${EXECUTOR_BINDING}" \
	  --manifest "$${EXECUTOR_MANIFEST}" \
	  --absence-evidence "$${STAGING_POST_DESTROY_EVIDENCE}" \
	  --registry "$${LIVENESS_SENTINEL_REGISTRY}" \
	  --config "$${LIVENESS_CONFIG}" \
	  --sops-file "$${SOPS_FILE}" \
	  $${BOUND_CLEANUP_MANIFEST:+--bound-cleanup-manifest "$${BOUND_CLEANUP_MANIFEST}"} \
	  $${REISSUED_CLEANUP_MANIFEST:+--reissued-cleanup-manifest "$${REISSUED_CLEANUP_MANIFEST}"} \
	  --output "$${DEONBOARD_EVIDENCE}"

retire-expired-disposable-liveness:
	@test -n "$${EXECUTOR_MANIFEST}" -a -n "$${EXECUTOR_RECEIPT}" || { echo "usage: make retire-expired-disposable-liveness EXECUTOR_MANIFEST=… EXECUTOR_RECEIPT=…"; exit 1; }
	@build-gate -- python3 ./scripts/disposable_liveness_executor.py retire-expired \
	  --manifest "$${EXECUTOR_MANIFEST}" \
	  --output "$${EXECUTOR_RECEIPT}"

.PHONY: retire-unbound-staging-client
retire-unbound-staging-client:
	@test -n "$${UNBOUND_STAGING_INTENT}" -a -n "$${STAGING_CLEANUP_MANIFEST}" \
	  -a -n "$${STAGING_POST_DESTROY_EVIDENCE}" \
	  -a -n "$${SOPS_FILE}" -a -n "$${UNBOUND_CLIENT_JOURNAL}" \
	  -a -n "$${UNBOUND_CLIENT_RECEIPT}" || { echo "usage: make retire-unbound-staging-client UNBOUND_STAGING_INTENT=… STAGING_CLEANUP_MANIFEST=… STAGING_POST_DESTROY_EVIDENCE=… SOPS_FILE=… UNBOUND_CLIENT_JOURNAL=… UNBOUND_CLIENT_RECEIPT=…"; exit 1; }
	@build-gate -- python3 ./scripts/retire-unbound-staging-client.py \
	  --intent "$${UNBOUND_STAGING_INTENT}" \
	  --cleanup-manifest "$${STAGING_CLEANUP_MANIFEST}" \
	  --absence-evidence "$${STAGING_POST_DESTROY_EVIDENCE}" \
	  --sops-file "$${SOPS_FILE}" \
	  --journal "$${UNBOUND_CLIENT_JOURNAL}" \
	  --receipt "$${UNBOUND_CLIENT_RECEIPT}"

.PHONY: retire-unbound-staging-executor
retire-unbound-staging-executor:
	@test -n "$${UNBOUND_STAGING_INTENT}" -a -n "$${STAGING_CLEANUP_MANIFEST}" \
	  -a -n "$${STAGING_POST_DESTROY_EVIDENCE}" \
	  -a -n "$${SOPS_FILE}" -a -n "$${UNBOUND_CLIENT_JOURNAL}" \
	  -a -n "$${UNBOUND_CLIENT_RECEIPT}" -a -n "$${UNBOUND_EXECUTOR_RECEIPT}" || { echo "usage: make retire-unbound-staging-executor with the unbound-client inputs and UNBOUND_EXECUTOR_RECEIPT"; exit 1; }
	@build-gate -- python3 ./scripts/retire-unbound-staging-executor.py \
	  --intent "$${UNBOUND_STAGING_INTENT}" \
	  --cleanup-manifest "$${STAGING_CLEANUP_MANIFEST}" \
	  --absence-evidence "$${STAGING_POST_DESTROY_EVIDENCE}" \
	  --sops-file "$${SOPS_FILE}" \
	  --journal "$${UNBOUND_CLIENT_JOURNAL}" \
	  --receipt "$${UNBOUND_CLIENT_RECEIPT}" \
	  --executor-receipt "$${UNBOUND_EXECUTOR_RECEIPT}"

probing-summary:
	PROVIDER=$(PROVIDER) ENV=$(ENV) ./scripts/probing-summary.sh

tspu-canary:
	./scripts/tspu-canary.sh

emit-sbom:
	VPN_SECRETS_FILE=$(SECRETS_FILE) SBOM_LABEL=$(ENV) python3 ./scripts/emit-sbom.py

audit-log:
	./scripts/audit-log.sh read

audit-log-append:
	@test -n "$(ACTION)" || { echo "usage: make audit-log-append ACTION=… [CLIENT=…] [NOTE=…]"; exit 1; }
	ENV=$(ENV) PROVIDER=$(PROVIDER) ./scripts/audit-log.sh append \
	  --action $(ACTION) \
	  $(if $(CLIENT),--client $(CLIENT)) \
	  $(if $(NOTE),--note "$(NOTE)")

check-killswitch:
	@test -n "$(BUNDLE)" || { echo "usage: make check-killswitch BUNDLE=phone.singbox.json"; exit 1; }
	python3 ./scripts/check-singbox-killswitch.py $(BUNDLE)

# The fleet file is the persistent configuration for this host's entire cron block.
ifneq ($(filter install-operator-crons,$(MAKECMDGOALS)),)
export WARM_SPARE_ENV PAYLOAD_THROTTLE_HOST STATE_IDENTITY_SOPS_FILE MONITOR_STATE_IDENTITY_SOPS_FILE
export STATE_PASSPHRASE_SOPS_FILE SELF_STEAL_SOPS_FILE SELF_STEAL_DNS_ENV_FILE SOPS_FILE SOPS_AGE_KEY_FILE
export NTFY_URL DOH_URL OPERATOR_PATH
endif
install-operator-crons:
	./scripts/install-operator-crons.sh $(if $(filter 1 yes true,$(DRY_RUN)),--preview) \
	  $(if $(filter 1 yes true,$(ALLOW_CRON_REMOVALS)),--allow-removals)

remove-operator-crons:
	./scripts/install-operator-crons.sh --remove

# Keep operator-supplied values literal. The controller validates every path,
# exact inventory alias, component, environment and confirmation boundary.
OBSERVABILITY_INVENTORY ?= $(ANSIBLE_DIR)/inventory/generated.ini
OBSERVABILITY_ENVIRONMENT ?=
OBSERVABILITY_KNOWN_HOSTS ?= $(HOME)/.ssh/known_hosts
OBSERVABILITY_SECRETS_FILE ?= $(SECRETS_FILE)

ifneq ($(filter observability-render observability-check observability-validate observability-status observability-host-bootstrap observability-drill observability-deploy observability-rotate observability-rollback observability-remove observability-silence-create observability-silence-delete,$(MAKECMDGOALS)),)
ifneq ($(words $(MAKECMDGOALS)),1)
$(error observability operator commands require exactly one make goal)
endif
override OBSERVABILITY_INVENTORY_LITERAL := $(if $(filter file default undefined,$(origin OBSERVABILITY_INVENTORY)),$(OBSERVABILITY_INVENTORY),$(value OBSERVABILITY_INVENTORY))
override OBSERVABILITY_HOST_LITERAL := $(value OBSERVABILITY_HOST)
override OBSERVABILITY_ENVIRONMENT_LITERAL := $(if $(filter file default undefined,$(origin OBSERVABILITY_ENVIRONMENT)),$(OBSERVABILITY_ENVIRONMENT),$(value OBSERVABILITY_ENVIRONMENT))
override OBSERVABILITY_COMPONENT_LITERAL := $(value OBSERVABILITY_COMPONENT)
override OBSERVABILITY_KNOWN_HOSTS_LITERAL := $(if $(filter file default undefined,$(origin OBSERVABILITY_KNOWN_HOSTS)),$(OBSERVABILITY_KNOWN_HOSTS),$(value OBSERVABILITY_KNOWN_HOSTS))
override OBSERVABILITY_SECRETS_LITERAL := $(if $(filter file default undefined,$(origin OBSERVABILITY_SECRETS_FILE)),$(OBSERVABILITY_SECRETS_FILE),$(value OBSERVABILITY_SECRETS_FILE))
override OBSERVABILITY_VARS_LITERAL := $(value OBSERVABILITY_VARS)
override OBSERVABILITY_ROLLBACK_MANIFEST_LITERAL := $(value OBSERVABILITY_ROLLBACK_MANIFEST)
override OBSERVABILITY_SILENCE_OWNER_LITERAL := $(value OBSERVABILITY_SILENCE_OWNER)
override OBSERVABILITY_DRILL_RECEIPT_LITERAL := $(value OBSERVABILITY_DRILL_RECEIPT)
override OBSERVABILITY_SILENCE_REQUEST_LITERAL := $(value OBSERVABILITY_SILENCE_REQUEST)
override OBSERVABILITY_SILENCE_ID_LITERAL := $(value OBSERVABILITY_SILENCE_ID)
override OBSERVABILITY_BOOTSTRAP_CHECK_LITERAL := $(value OBSERVABILITY_BOOTSTRAP_CHECK)
ifeq ($(strip $(OBSERVABILITY_ENVIRONMENT_LITERAL)),)
$(error observability operator commands require OBSERVABILITY_ENVIRONMENT explicitly)
endif
export OBSERVABILITY_INVENTORY_LITERAL OBSERVABILITY_HOST_LITERAL
export OBSERVABILITY_ENVIRONMENT_LITERAL OBSERVABILITY_COMPONENT_LITERAL
export OBSERVABILITY_KNOWN_HOSTS_LITERAL OBSERVABILITY_SECRETS_LITERAL
export OBSERVABILITY_VARS_LITERAL OBSERVABILITY_ROLLBACK_MANIFEST_LITERAL OBSERVABILITY_SILENCE_OWNER_LITERAL
export OBSERVABILITY_SILENCE_REQUEST_LITERAL OBSERVABILITY_SILENCE_ID_LITERAL
export OBSERVABILITY_BOOTSTRAP_CHECK_LITERAL
export OBSERVABILITY_DRILL_RECEIPT_LITERAL
unexport OBSERVABILITY_SILENCE_OWNER OBSERVABILITY_SILENCE_REQUEST OBSERVABILITY_SILENCE_ID
unexport OBSERVABILITY_BOOTSTRAP_CHECK OBSERVABILITY_DRILL_RECEIPT
unexport MAKEFLAGS MFLAGS
MAKEOVERRIDES :=
endif

define observability_common
	  --inventory "$${OBSERVABILITY_INVENTORY_LITERAL}" \
	  --host "$${OBSERVABILITY_HOST_LITERAL}" \
	  --environment "$${OBSERVABILITY_ENVIRONMENT_LITERAL}" \
	  --component "$${OBSERVABILITY_COMPONENT_LITERAL}" \
	  --known-hosts "$${OBSERVABILITY_KNOWN_HOSTS_LITERAL}"
endef

observability-render:
	@python3 scripts/observability-operator.py render $(observability_common) \
	    --secrets "$${OBSERVABILITY_SECRETS_LITERAL}" --vars "$${OBSERVABILITY_VARS_LITERAL}"

observability-pki-prepare:
	@python3 scripts/prepare-observability-pki.py \
	  --config "$${OBSERVABILITY_PKI_CONFIG_LITERAL}" --output "$${OBSERVABILITY_PKI_OUTPUT_LITERAL}"

observability-check:
	@python3 scripts/observability-operator.py check $(observability_common) \
	  --secrets "$${OBSERVABILITY_SECRETS_LITERAL}" --vars "$${OBSERVABILITY_VARS_LITERAL}" --confirm-host-access

observability-validate:
	@python3 scripts/observability-operator.py validate $(observability_common) \
	  --secrets "$${OBSERVABILITY_SECRETS_LITERAL}" --vars "$${OBSERVABILITY_VARS_LITERAL}"

observability-status:
	@python3 scripts/observability-operator.py status $(observability_common)

observability-host-bootstrap:
	@case "$${OBSERVABILITY_BOOTSTRAP_CHECK_LITERAL}" in \
	  ""|0|false|no) mode=--confirm ;; \
	  1|true|yes) mode=--check ;; \
	  *) echo "OBSERVABILITY_BOOTSTRAP_CHECK must be 0 or 1" >&2; exit 2 ;; \
	 esac; \
	 python3 scripts/observability-operator.py bootstrap $(observability_common) "$$mode"

observability-drill:
	@python3 scripts/observability-operator.py drill $(observability_common) \
	  --confirm-notification --silence-owner "$${OBSERVABILITY_SILENCE_OWNER_LITERAL}" \
	  $${OBSERVABILITY_DRILL_RECEIPT_LITERAL:+--receipt "$${OBSERVABILITY_DRILL_RECEIPT_LITERAL}"}

observability-deploy:
	@python3 scripts/observability-operator.py deploy $(observability_common) \
	  --secrets "$${OBSERVABILITY_SECRETS_LITERAL}" --vars "$${OBSERVABILITY_VARS_LITERAL}" \
	  --confirm

observability-silence-create:
	@python3 scripts/observability-operator.py silence-create $(observability_common) \
	  --silence-owner "$${OBSERVABILITY_SILENCE_OWNER_LITERAL}" \
	  --request "$${OBSERVABILITY_SILENCE_REQUEST_LITERAL}" --confirm

observability-silence-delete:
	@python3 scripts/observability-operator.py silence-delete $(observability_common) \
	  --silence-owner "$${OBSERVABILITY_SILENCE_OWNER_LITERAL}" \
	  --silence-id "$${OBSERVABILITY_SILENCE_ID_LITERAL}" --confirm

observability-rotate:
	@python3 scripts/observability-operator.py rotate $(observability_common) \
	  --secrets "$${OBSERVABILITY_SECRETS_LITERAL}" --vars "$${OBSERVABILITY_VARS_LITERAL}" \
	  --confirm

observability-rollback:
	@python3 scripts/observability-operator.py rollback $(observability_common) \
	  --secrets "$${OBSERVABILITY_SECRETS_LITERAL}" --vars "$${OBSERVABILITY_VARS_LITERAL}" \
	  --rollback-manifest "$${OBSERVABILITY_ROLLBACK_MANIFEST_LITERAL}" \
	  --confirm

observability-remove:
	@python3 scripts/observability-operator.py remove $(observability_common) \
	  --vars "$${OBSERVABILITY_VARS_LITERAL}" --confirm

observability-staging-prepare:
	@python3 scripts/prepare-observability-staging.py prepare \
	  --root "$${OBSERVABILITY_STAGING_ROOT_LITERAL}" \
	  --config "$${OBSERVABILITY_STAGING_CONFIG_LITERAL}" \
	  --telegram-input "$${OBSERVABILITY_STAGING_TELEGRAM_INPUT_LITERAL}"

observability-staging-materialize:
	@python3 scripts/prepare-observability-staging.py materialize \
	  --root "$${OBSERVABILITY_STAGING_ROOT_LITERAL}"

observability-staging-acceptance:
	@python3 scripts/observability-staging-acceptance.py advance \
	  --manifest "$${OBSERVABILITY_STAGING_ACCEPTANCE_MANIFEST_LITERAL}" \
	  --journal "$${OBSERVABILITY_STAGING_ACCEPTANCE_JOURNAL_LITERAL}" \
	  --receipts "$${OBSERVABILITY_STAGING_ACCEPTANCE_RECEIPTS_LITERAL}" --confirm

observability-staging-cleanup-preflight:
	@if [ -n "$${OBSERVABILITY_STAGING_CLEANUP_MANIFEST_LITERAL}" ]; then \
	  python3 scripts/observability-staging-cleanup.py preflight --manifest "$${OBSERVABILITY_STAGING_CLEANUP_MANIFEST_LITERAL}"; \
	 else \
	  python3 scripts/observability-staging-cleanup.py preflight; \
	 fi

observability-staging-cleanup-snapshot:
	@python3 scripts/observability-staging-cleanup.py snapshot \
	  --acceptance-journal "$${OBSERVABILITY_STAGING_CLEANUP_JOURNAL_LITERAL}" \
	  --output "$${OBSERVABILITY_STAGING_CLEANUP_SNAPSHOT_LITERAL}"

observability-staging-cleanup-seal:
	@python3 scripts/observability-staging-cleanup.py seal \
	  --snapshot "$${OBSERVABILITY_STAGING_CLEANUP_SNAPSHOT_LITERAL}" \
	  --approval "$${OBSERVABILITY_STAGING_CLEANUP_APPROVAL_LITERAL}" \
	  --output "$${OBSERVABILITY_STAGING_CLEANUP_MANIFEST_LITERAL}"

observability-staging-cleanup-validate:
	@python3 scripts/observability-staging-cleanup.py validate \
	  --manifest "$${OBSERVABILITY_STAGING_CLEANUP_MANIFEST_LITERAL}" \
	  --acceptance-journal "$${OBSERVABILITY_STAGING_CLEANUP_JOURNAL_LITERAL}"

observability-staging-cleanup:
	@python3 scripts/observability-staging-cleanup.py run \
	  --manifest "$${OBSERVABILITY_STAGING_CLEANUP_MANIFEST_LITERAL}" \
	  --acceptance-journal "$${OBSERVABILITY_STAGING_CLEANUP_JOURNAL_LITERAL}" \
	  --receipt "$${OBSERVABILITY_STAGING_CLEANUP_RECEIPT_LITERAL}" --confirm

scan-targets:
	@test -n "$(SEEDS)$(CIDR)$(CRAWL)" || { \
	  echo "scan-targets needs one of:"; \
	  echo "  make scan-targets SEEDS=path/to/seeds.txt"; \
	  echo "  make scan-targets CIDR=198.51.100.0/24"; \
	  echo "  make scan-targets CRAWL=https://launchpad.net/ubuntu/+archivemirrors"; \
	  exit 1; }
	./scripts/scan-reality-targets.sh \
	  $(if $(SEEDS),--seeds $(SEEDS)) \
	  $(if $(CIDR),--cidr $(CIDR)) \
	  $(if $(CRAWL),--crawl $(CRAWL)) \
	  $(if $(THREADS),--threads $(THREADS)) \
	  $(if $(TIMEOUT),--timeout $(TIMEOUT)) \
	  $(if $(TOP),--top $(TOP)) \
	  $(if $(VALIDATE),--validate)

ifneq ($(filter blue-green,$(MAKECMDGOALS)),)
override BLUE_GREEN_REQUESTED_ENV := $(value ENV)
override BLUE_ENV := $(value BLUE_ENV)
override BLUE_GREEN_SOURCE_ENV := $(or $(value BLUE_ENV),$(value ENV))
override GREEN_ENV := $(value GREEN_ENV)
override GREEN_SOPS_FILE := $(value GREEN_SOPS_FILE)
override DEVICE_MIGRATION_PLAN := $(value DEVICE_MIGRATION_PLAN)
override DEVICE_MIGRATION_APPROVAL := $(value DEVICE_MIGRATION_APPROVAL)
override BLUE_COHORT := $(value BLUE_COHORT)
override GREEN_COHORT := $(value GREEN_COHORT)
export BLUE_ENV BLUE_GREEN_ENV_EXPLICIT BLUE_GREEN_REQUESTED_ENV BLUE_GREEN_SOURCE_ENV GREEN_ENV GREEN_SOPS_FILE DEVICE_MIGRATION_PLAN DEVICE_MIGRATION_APPROVAL BLUE_COHORT GREEN_COHORT
endif
blue-green:
	@if test "$${BLUE_GREEN_ENV_EXPLICIT}" = 1 && test -n "$${BLUE_ENV}" && test "$${BLUE_ENV}" != "$${BLUE_GREEN_REQUESTED_ENV}"; then echo "BLUE_ENV and ENV select different environments; set only one" >&2; exit 1; fi
	@test -n "$${GREEN_ENV:-}" || { echo "GREEN_ENV=<name> required (e.g. green, spare2)"; exit 1; }
	@test -n "$${BLUE_GREEN_SOURCE_ENV:-}" || { echo "BLUE_ENV or ENV required"; exit 1; }
	PROVIDER="$${PROVIDER}" BLUE_ENV="$${BLUE_GREEN_SOURCE_ENV}" GREEN_ENV="$${GREEN_ENV}" ./scripts/blue-green.sh

bats-test:
	bats tests/bats/

vpnd-test:
	PYTHONPATH=vpnd/src python3 -m pytest -c vpnd/pyproject.toml vpnd/tests --fail-on-vpnd-skip --vpnd-results=$(CURDIR)/vpnd/test-results.json

vpnd-mutants:
	./scripts/test-vpnd-mutants.sh

endif

.PHONY: test-hysteria-ech-runtime test-hysteria-resource-profiles
test-hysteria-ech-runtime test-hysteria-resource-profiles:
	@test "$$(uname -s)" = Linux && test "$$(id -u)" = 0 && test "$${TRANSPORT_NATIVE_ISOLATED:-}" = 1 || { echo "Hysteria acceptance requires an owned isolated Linux root environment" >&2; exit 1; }
	env -u MAKELEVEL -u MAKEFLAGS -u MFLAGS -u MAKEOVERRIDES python3 -m pytest \
	  tests/unit/test_hysteria_ech_native.py --fail-on-skip -v -s

.PHONY: test-reality-target-validation
test-reality-target-validation:
	env -u MAKELEVEL -u MAKEFLAGS -u MFLAGS -u MAKEOVERRIDES python3 -m pytest tests/unit/test_validate_reality_target.py tests/unit/test_validate_reality_target_native.py tests/unit/test_monitor_reality_target.py tests/unit/test_scan_reality_targets.py --fail-on-skip -q

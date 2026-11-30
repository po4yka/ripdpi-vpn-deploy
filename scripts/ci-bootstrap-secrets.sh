#!/usr/bin/env bash
# shellcheck shell=bash
# Generate a complete, self-contained secrets YAML for a CI deploy.
# Used by .github/workflows/real-vps-deploy.yml — no SOPS-encrypted
# blob is committed to the repo; every CI run gets fresh crypto.
#
# What this script generates:
#   * REALITY x25519 keypair (xray)
#   * one test client plus one dedicated watchdog UUID + shortId
#   * a self-signed cert (CA + leaf) for nginx_xhttp + hysteria, SAN-
#     covering the ${SERVER_NAME} the workflow uses
#   * distinct internal normalizer/gateway passwords
#   * Hysteria client password
#   * AmneziaWG server private key + four random H1-H4 singleton strings + one
#     peer (the role itself is disabled in the CI deploy via
#     group_vars, but the schema still needs the fields)
#   * naive_secrets fields (role disabled)
#   * geodata pinned URLs + sha256 (placeholders unless the GEODATA_*
#     pins below are supplied; the role's get_url is gated on
#     vpn.enable_geodata)
#   * backup restic_password
#   * watchdog_secrets.ntfy_topic + owned REALITY probe URL
#
# What this script does NOT generate:
#   * Xray / Hysteria release-asset sha256s — the script reads
#     xray.version + hysteria.version from the example schema and takes
#     the reviewed amd64 and arm64 digests of those releases from
#     ansible/roles/liveness-sentinel/files/runtime-pins.json (Xray) and
#     scripts/security-runtime-artifacts.json (Hysteria). It downloads
#     each asset and refuses when its sha256 differs from the pin.
#
# Required env:
#   OUT          path to write the YAML (e.g. /tmp/vpn-ci.secrets.yaml)
#   SERVER_NAME  hostname the cert covers (e.g. vpn-ci.example.test)
#   CLIENT_NAME  test client name (default: ci-test)
#   PROVIDER, ENV, COHORTS  exact disposable host and profile registry bindings
#   REALITY_TARGET       owned REALITY target as host:port
#   REALITY_SERVER_NAME  TLS server name for REALITY
#   WATCHDOG_CANARY_URL  owned HTTPS endpoint returning exactly 204; optional
#                        only for workflows that explicitly disable watchdog
# Optional source-build triple (all or none; exact lowercase hex only):
#   XRAY_SOURCE_COMMIT                reviewed 40-64 character source commit
#   XRAY_SOURCE_LINUX_AMD64_SHA256    expected amd64 built-binary digest
#   XRAY_SOURCE_LINUX_ARM64_SHA256    expected arm64 built-binary digest
# Optional geodata pins (all or none) for cohorts that enable geodata, such
# as device-full-staging; without them the geodata section is a placeholder:
#   GEODATA_GEOSITE_URL, GEODATA_GEOIP_URL          pinned https release URLs
#   GEODATA_GEOSITE_SHA256, GEODATA_GEOIP_SHA256    their lowercase sha256
set -euo pipefail

OUT="${OUT:?OUT path is required}"
SERVER_NAME="${SERVER_NAME:?SERVER_NAME is required}"
CLIENT_NAME="${CLIENT_NAME:-ci-test}"
REALITY_TARGET="${REALITY_TARGET:?REALITY_TARGET is required}"
REALITY_SERVER_NAME="${REALITY_SERVER_NAME:?REALITY_SERVER_NAME is required}"
WATCHDOG_CANARY_URL="${WATCHDOG_CANARY_URL:-https://canary.invalid/healthz}"
XRAY_SOURCE_COMMIT="${XRAY_SOURCE_COMMIT:-}"
XRAY_SOURCE_LINUX_AMD64_SHA256="${XRAY_SOURCE_LINUX_AMD64_SHA256:-}"
XRAY_SOURCE_LINUX_ARM64_SHA256="${XRAY_SOURCE_LINUX_ARM64_SHA256:-}"

if [[ -n "$XRAY_SOURCE_COMMIT" || -n "$XRAY_SOURCE_LINUX_AMD64_SHA256" || -n "$XRAY_SOURCE_LINUX_ARM64_SHA256" ]]; then
  [[ "$XRAY_SOURCE_COMMIT" =~ ^[0-9a-f]{40,64}$ ]] || {
    echo "ci-bootstrap-secrets: invalid XRAY_SOURCE_COMMIT" >&2; exit 2; }
  [[ "$XRAY_SOURCE_LINUX_AMD64_SHA256" =~ ^[0-9a-f]{64}$ ]] || {
    echo "ci-bootstrap-secrets: invalid XRAY_SOURCE_LINUX_AMD64_SHA256" >&2; exit 2; }
  [[ "$XRAY_SOURCE_LINUX_ARM64_SHA256" =~ ^[0-9a-f]{64}$ ]] || {
    echo "ci-bootstrap-secrets: invalid XRAY_SOURCE_LINUX_ARM64_SHA256" >&2; exit 2; }
  xray_source_fields="  source_commit: \"${XRAY_SOURCE_COMMIT}\"
  source_linux_amd64_sha256: \"${XRAY_SOURCE_LINUX_AMD64_SHA256}\"
  source_linux_arm64_sha256: \"${XRAY_SOURCE_LINUX_ARM64_SHA256}\""
else
  xray_source_fields=""
fi

GEODATA_GEOSITE_URL="${GEODATA_GEOSITE_URL:-}"
GEODATA_GEOIP_URL="${GEODATA_GEOIP_URL:-}"
GEODATA_GEOSITE_SHA256="${GEODATA_GEOSITE_SHA256:-}"
GEODATA_GEOIP_SHA256="${GEODATA_GEOIP_SHA256:-}"
if [[ -n "$GEODATA_GEOSITE_URL$GEODATA_GEOIP_URL$GEODATA_GEOSITE_SHA256$GEODATA_GEOIP_SHA256" ]]; then
  for url in "$GEODATA_GEOSITE_URL" "$GEODATA_GEOIP_URL"; do
    [[ "$url" =~ ^https://[A-Za-z0-9.-]+/[^[:space:]\"]+$ ]] || {
      echo "ci-bootstrap-secrets: geodata pins need both https URLs and both sha256 values" >&2; exit 2; }
  done
  for digest in "$GEODATA_GEOSITE_SHA256" "$GEODATA_GEOIP_SHA256"; do
    [[ "$digest" =~ ^[0-9a-f]{64}$ ]] || {
      echo "ci-bootstrap-secrets: geodata pins need both https URLs and both sha256 values" >&2; exit 2; }
  done
else
  # Placeholders keep the schema valid where the cohort disables geodata.
  GEODATA_GEOSITE_URL="https://example.invalid/geosite.dat"
  GEODATA_GEOIP_URL="https://example.invalid/geoip.dat"
  GEODATA_GEOSITE_SHA256="$(printf '0%.0s' {1..64})"
  GEODATA_GEOIP_SHA256="$(printf '0%.0s' {1..64})"
fi

: "${PROVIDER:?PROVIDER is required}" "${ENV:?ENV is required}" "${COHORTS:?COHORTS is required}"

REPO_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
EXAMPLE="${REPO_ROOT}/secrets/prod.secrets.example.yaml"
[[ -f "$EXAMPLE" ]] || { echo "missing $EXAMPLE" >&2; exit 2; }
XHTTP_ORIGIN="$(SERVER_NAME="$SERVER_NAME" XHTTP_PUBLIC_PORT="${XHTTP_PUBLIC_PORT:-8443}" \
  python3 - "$REPO_ROOT" <<'PY'
import os
import re
import sys
sys.path.insert(0, sys.argv[1] + "/scripts")
from transport_semantics import served_origin
port = os.environ["XHTTP_PUBLIC_PORT"]
if not re.fullmatch(r"[1-9][0-9]{0,4}", port):
    raise SystemExit("ci-bootstrap-secrets: invalid primary HTTPS port")
try:
    print(served_origin(os.environ["SERVER_NAME"], int(port)))
except ValueError:
    raise SystemExit("ci-bootstrap-secrets: invalid primary HTTPS origin") from None
PY
)"

for tool in openssl python3 curl sha256sum uuidgen wg; do
  command -v "$tool" >/dev/null 2>&1 || {
    echo "ci-bootstrap-secrets: missing tool '$tool'" >&2; exit 2; }
done

# ---------------------------------------------------------------------------
# Read versions from the schema so CI matches the v1 default.
# ---------------------------------------------------------------------------
xray_version="$(python3 -c "
import yaml; d=yaml.safe_load(open('$EXAMPLE')) or {}
print((d.get('xray') or {}).get('version') or 'v26.10.31')
")"
hys_version="$(python3 -c "
import yaml; d=yaml.safe_load(open('$EXAMPLE')) or {}
print((d.get('hysteria') or {}).get('version') or 'v2.13.0')
")"

# ---------------------------------------------------------------------------
# Verify each release asset against its reviewed sha256 pin.
# ---------------------------------------------------------------------------
tmpdir="$(mktemp -d)"
trap 'rm -rf "$tmpdir"' EXIT
python3 - "$REPO_ROOT" "$xray_version" "$hys_version" > "$tmpdir/pins" <<'PY'
import json
import re
import sys
root, xray_version, hysteria_version = sys.argv[1:]
with open(root + "/ansible/roles/liveness-sentinel/files/runtime-pins.json") as source:
    xray = json.load(source)["engines"]["xray"]
with open(root + "/scripts/security-runtime-artifacts.json") as source:
    runtime = json.load(source)
if "v" + xray["version"] != xray_version:
    raise SystemExit("ci-bootstrap-secrets: reviewed Xray pins do not name xray.version")
if not runtime["hysteria_release_identity"].startswith(hysteria_version + "-"):
    raise SystemExit("ci-bootstrap-secrets: reviewed Hysteria pins do not name hysteria.version")
if re.fullmatch(r"runtime-go[0-9]+\.[0-9]+\.[0-9]+-[0-9]{8}", runtime["release"]) is None:
    raise SystemExit("ci-bootstrap-secrets: invalid reviewed Hysteria release")
rows = [(f"xray-linux-{arch}",
         xray["url"].format(version=xray["version"], archive=xray["archives"][arch]["name"]),
         xray["archives"][arch]["sha256"]) for arch in ("amd64", "arm64")]
rows += [(f"hysteria-linux-{arch}",
          f"https://github.com/po4yka/ripdpi-vpn-deploy/releases/download/{runtime['release']}/hysteria-linux-{arch}",
          runtime["artifacts"][f"hysteria-linux-{arch}"]) for arch in ("amd64", "arm64")]
for label, url, digest in rows:
    if re.fullmatch(r"[0-9a-f]{64}", digest) is None or re.fullmatch(r"https://github\.com/\S+", url) is None:
        raise SystemExit(f"ci-bootstrap-secrets: invalid reviewed pin for {label}")
    print(label, url, digest)
PY
echo "ci-bootstrap: verifying release assets of ${xray_version} + ${hys_version}" >&2
while read -r label url pin; do
  curl -fsSL --connect-timeout 10 --max-time 120 -o "$tmpdir/$label" "$url" </dev/null
  [[ "$(sha256sum "$tmpdir/$label" | awk '{print $1}')" == "$pin" ]] || {
    echo "ci-bootstrap-secrets: ${label} release asset does not match its reviewed sha256 pin" >&2; exit 2; }
  case "$label" in
    xray-linux-amd64) xray_amd64_sha="$pin" ;;
    xray-linux-arm64) xray_arm64_sha="$pin" ;;
    hysteria-linux-amd64) hys_amd64_sha="$pin" ;;
    hysteria-linux-arm64) hys_arm64_sha="$pin" ;;
  esac
done < "$tmpdir/pins"

# ---------------------------------------------------------------------------
# REALITY keypair from the already checksum-verified pinned CI runtime.
# ---------------------------------------------------------------------------
command -v xray >/dev/null 2>&1 || { echo 'ci-bootstrap: verified xray required' >&2; exit 2; }
xray version | head -1 | grep -F "Xray ${xray_version#v} " >/dev/null || {
  echo 'ci-bootstrap: xray version mismatch' >&2; exit 2; }
reality_raw="$(xray x25519)"
reality_priv="$(echo "$reality_raw" | awk -F': ' '/Private/{print $2}' | tr -d '\r\n ')"
reality_pub="$( echo "$reality_raw" | awk -F': ' '/Public/ {print $2}' | tr -d '\r\n ')"

# ---------------------------------------------------------------------------
# Self-signed cert covering SERVER_NAME.
# ---------------------------------------------------------------------------
openssl req -x509 -newkey rsa:2048 -nodes -days 30 \
  -keyout "$tmpdir/key.pem" -out "$tmpdir/cert.pem" \
  -subj "/CN=${SERVER_NAME}" \
  -addext "subjectAltName=DNS:${SERVER_NAME}" \
  >/dev/null 2>&1
cert_pem="$(awk '{printf "    %s\n",$0}' "$tmpdir/cert.pem")"
key_pem="$( awk '{printf "    %s\n",$0}' "$tmpdir/key.pem")"

openssl req -x509 -newkey rsa:2048 -nodes -days 30 \
  -keyout "$tmpdir/self-steal-key.pem" -out "$tmpdir/self-steal-cert.pem" \
  -subj "/CN=${REALITY_SERVER_NAME}" \
  -addext "subjectAltName=DNS:${REALITY_SERVER_NAME}" \
  >/dev/null 2>&1
self_steal_cert_pem="$(awk '{printf "    %s\n",$0}' "$tmpdir/self-steal-cert.pem")"
self_steal_key_pem="$( awk '{printf "    %s\n",$0}' "$tmpdir/self-steal-key.pem")"

# ---------------------------------------------------------------------------
# Per-client creds + AWG materials.
# ---------------------------------------------------------------------------
uuid="$(uuidgen | tr 'A-Z' 'a-z')"
sid="$(openssl rand -hex 4)"
watchdog_uuid="$(uuidgen | tr 'A-Z' 'a-z')"
watchdog_sid="$(openssl rand -hex 4)"
hys_pw="$(openssl rand -base64 24 | tr -d '/+=' | head -c 24)"
# Dedicated runtime adoption and rollback probe; never a device credential.
hys_acceptance_pw="$(openssl rand -base64 24 | tr -d '/+=' | head -c 24)"
egress_direct_xray="$(openssl rand -hex 32)"
egress_direct_hysteria="$(openssl rand -hex 32)"
egress_warp_xray="$(openssl rand -hex 32)"
egress_direct_gateway="$(openssl rand -hex 32)"
egress_warp_gateway="$(openssl rand -hex 32)"
awg_priv="$(wg genkey)"
peer_priv="$(wg genkey)"
peer_pub="$(echo "$peer_priv" | wg pubkey)"
peer_psk="$(wg genpsk)"
restic_pw="$(openssl rand -base64 32 | tr -d '\n')"
ntfy_topic="ci-$(openssl rand -hex 8)"
naive_pw="$(openssl rand -base64 24 | tr -d '/+=' | head -c 24)"
naive_probe="$(openssl rand -hex 16)"
H1="$(od -An -N4 -tu4 /dev/urandom | tr -d ' ')"
H2="$(od -An -N4 -tu4 /dev/urandom | tr -d ' ')"
H3="$(od -An -N4 -tu4 /dev/urandom | tr -d ' ')"
H4="$(od -An -N4 -tu4 /dev/urandom | tr -d ' ')"

# ---------------------------------------------------------------------------
# Emit the YAML.
# ---------------------------------------------------------------------------
umask 077
cat > "$OUT" <<YAML
# Generated by scripts/ci-bootstrap-secrets.sh on $(date -u +%Y-%m-%dT%H:%M:%SZ)
# CI-only synthetic values. NEVER promote this file to a production env.

transport_egress_secrets:
  direct_xray_password: "${egress_direct_xray}"
  direct_hysteria_password: "${egress_direct_hysteria}"
  warp_xray_password: "${egress_warp_xray}"
  direct_gateway_password: "${egress_direct_gateway}"
  warp_gateway_password: "${egress_warp_gateway}"

xray:
  version: "${xray_version}"
  linux_amd64_sha256: "${xray_amd64_sha}"
  linux_arm64_sha256: "${xray_arm64_sha}"
${xray_source_fields}
  reality_private_key: "${reality_priv}"
  reality_public_key:  "${reality_pub}"
  target: "${REALITY_TARGET}"
  server_names: ["${REALITY_SERVER_NAME}"]
  xhttp_path: "/$(openssl rand -hex 16)"
  clients:
    - name: ${CLIENT_NAME}
      uuid: "${uuid}"
      short_id: "${sid}"
    - name: watchdog
      uuid: "${watchdog_uuid}"
      short_id: "${watchdog_sid}"
  cohorts: []

nginx_xhttp:
  server_name: "${SERVER_NAME}"
  cert_pem: |
$(echo "$cert_pem")
  key_pem: |
$(echo "$key_pem")

reality_self_steal:
  server_name: "${REALITY_SERVER_NAME}"
  cert_pem: |
$(echo "$self_steal_cert_pem")
  key_pem: |
$(echo "$self_steal_key_pem")

hysteria:
  version: "${hys_version}"
  linux_amd64_sha256: "${hys_amd64_sha}"
  linux_arm64_sha256: "${hys_arm64_sha}"
  cert_pem: |
$(echo "$cert_pem")
  key_pem: |
$(echo "$key_pem")
  bandwidth_up: "100 mbps"
  bandwidth_down: "200 mbps"
  masquerade_url: "${XHTTP_ORIGIN}"
  salamander_enabled: false
  salamander_password: ""
  clients:
    - name: ${CLIENT_NAME}
      password: "${hys_pw}"
    - name: runtime-acceptance-hysteria
      password: "${hys_acceptance_pw}"

naive_secrets:
  server_name: "${SERVER_NAME}"
  clients:
    - name: ${CLIENT_NAME}
      username: "ci-user"
      password: "${naive_pw}"
  probe_resistance_secret: "${naive_probe}"
  cert_pem: |
$(echo "$cert_pem")
  key_pem: |
$(echo "$key_pem")

geodata:
  geosite_url: "${GEODATA_GEOSITE_URL}"
  geoip_url:   "${GEODATA_GEOIP_URL}"
  geosite_sha256: "${GEODATA_GEOSITE_SHA256}"
  geoip_sha256:   "${GEODATA_GEOIP_SHA256}"
  install_dir: /usr/local/share/xray
  refresh_interval: "1d"

amneziawg_go_version: "v0.2.12"
amneziawg_go_commit: "2e3f7d122ca8ef61e403fddc48a9db8fccd95dbf"
amneziawg_tools_version: "v1.0.20241018"
amneziawg_tools_commit: "c0b400c6dfc046f5cae8f3051b14cb61686fcf55"

amneziawg_secrets:
  instances:
    - name: awg0
      listen_port: 51820
      address_v4: "10.66.66.1/24"
      address_v6: "fd42:42:42::1/64"
      server_private_key: "${awg_priv}"
      jc: 4
      jmin: 40
      jmax: 70
      s1: 50
      s2: 100
      wire_profile: awg-3.1-ranges-v1
      h1: "${H1}"
      h2: "${H2}"
      h3: "${H3}"
      h4: "${H4}"
      peers:
        - name: ${CLIENT_NAME}
          public_key: "${peer_pub}"
          preshared_key: "${peer_psk}"
          allowed_ips:
            ipv4: "10.66.66.2/32"
            ipv6: "fd42:42:42::2/128"
backup:
  restic_password: "${restic_pw}"
  remote:
    enabled: false
    rclone_remote: ""
    rclone_path: ""
    transfers: 4
    bwlimit: "off"
    rclone_config: ""

watchdog_secrets:
  ntfy_topic: "${ntfy_topic}"
  reality_probe_url: "${WATCHDOG_CANARY_URL}"
  reality_probe_expected_status: 204

client_registry:
  ${CLIENT_NAME}:
    status: issued
    issued_at: "$(date -u +%Y-%m-%dT%H:%M:%SZ)"
    formats: []
    hosts: ["${PROVIDER:?}:${ENV:?}"]
    cohorts: ["${COHORTS:?}"]
    token_hash_prefix: ""
    token_expires: ""
    awg_public_key_fingerprint: "sha256:$(printf '%s' "$peer_pub" | sha256sum | cut -c1-16)"
    awg_binding: {provider: "${PROVIDER:?}", environment: "${ENV:?}", instance: awg0}
    awg_private_key: "${peer_priv}"
    awg_delivery_host: ""
    last_payload_identity: {}
YAML
chmod 0600 "$OUT"
echo "ci-bootstrap: wrote ${OUT} (xray=${xray_version} hysteria=${hys_version})"

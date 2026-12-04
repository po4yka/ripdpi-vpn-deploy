#!/usr/bin/env bash
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
URL="${IP_ASN_DATASET_URL:-https://iptoasn.com/data/ip2asn-combined.tsv.gz}"
CACHE_DIR="${IP_ASN_CACHE_DIR:-$REPO_ROOT/.cache/ip-asn}"
SERVICE="$REPO_ROOT/ansible/roles/subscription-host/files/vpn-field-report.py"

case "$URL" in
  https://*) ;;
  *) echo "refresh-ip-asn-dataset: IP_ASN_DATASET_URL must be https" >&2; exit 1 ;;
esac

WORK="$(mktemp -d "${TMPDIR:-/tmp}/ip-asn-refresh.XXXXXX")"
STAGE=""
trap 'rm -rf "$WORK"; [ -z "$STAGE" ] || rm -f "$STAGE"' EXIT

curl --fail --silent --show-error --location --proto '=https' --tlsv1.2 --max-time 300 \
  --max-filesize 104857600 --user-agent refresh-ip-asn-dataset \
  --dump-header "$WORK/headers" --output "$WORK/dataset.tsv.gz" "$URL"

if command -v sha256sum >/dev/null 2>&1; then
  SHA256="$(sha256sum "$WORK/dataset.tsv.gz" | cut -d' ' -f1)"
else
  SHA256="$(shasum -a 256 "$WORK/dataset.tsv.gz" | cut -d' ' -f1)"
fi

python3 -I - "$SERVICE" "$WORK/dataset.tsv.gz" "$SHA256" "$WORK/headers" > "$WORK/version" <<'PY'
import importlib.util
import sys
from email.utils import parsedate_to_datetime

service, dataset, sha256, headers = sys.argv[1:5]
spec = importlib.util.spec_from_file_location("vpn_field_report", service)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
module.AsnTable(dataset, sha256)
modified = [line.split(":", 1)[1].strip() for line in open(headers, encoding="latin-1")
            if line.lower().startswith("last-modified:")]
if not modified:
    sys.exit("refresh-ip-asn-dataset: the response has no Last-Modified header to version the dataset")
print(parsedate_to_datetime(modified[-1]).strftime("%Y%m%dT%H%M%SZ"))
PY
VERSION="$(cat "$WORK/version")"

TARGET="$CACHE_DIR/ip2asn-combined-$VERSION.tsv.gz"
mkdir -p "$CACHE_DIR"
STAGE="$(mktemp "$CACHE_DIR/.ip2asn-combined.XXXXXX")"
cp "$WORK/dataset.tsv.gz" "$STAGE"
if ! ln "$STAGE" "$TARGET" 2>/dev/null; then
  echo "refresh-ip-asn-dataset: $TARGET already exists; it is never replaced" >&2
  exit 1
fi
echo "Stored $TARGET"
echo "Pin it in subscription_field_report.network_hint:"
printf '    dataset_version: "%s"\n    dataset_sha256: "%s"\n' "$VERSION" "$SHA256"

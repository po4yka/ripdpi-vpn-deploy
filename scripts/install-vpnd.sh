#!/usr/bin/env bash
set -euo pipefail

if [[ "$(id -u)" -eq 0 && "${ALLOW_ROOT:-0}" != 1 ]]; then
  echo "error: refusing to run as root. Set ALLOW_ROOT=1 to override." >&2
  exit 1
fi
python3 -c 'import sys; sys.exit(0 if sys.version_info[:2] == (3, 12) else 1)' || {
  echo "error: vpnd requires Python 3.12; from the checkout, run: mise exec -- bash scripts/install-vpnd.sh" >&2
  exit 1
}
prefix="${PREFIX:-$HOME/.local}"
if [[ "$prefix" != /* ]]; then
  echo "error: PREFIX must be an absolute path" >&2
  exit 1
fi
unset PYTHONPATH PYTHONHOME VPN_ENV VPN_PROVIDER VPN_DEPLOY_ROOT

root="$(cd "$(dirname "$0")/.." && pwd -P)"
lock="$root/vpnd/requirements.txt"
digest="$(python3 -c 'import hashlib, sys; print(hashlib.sha256(open(sys.argv[1], "rb").read()).hexdigest()[:16])' "$lock")"
environment="$prefix/lib/vpnd/env-$digest"
manuals="$prefix/share/man/man1"
mkdir -p "$prefix/bin" "$prefix/lib/vpnd" "$manuals"
staging="$(mktemp -d "$prefix/lib/vpnd/.staging.XXXXXX")"
trap 'rm -rf "$staging"' EXIT

if ! "$environment/bin/python" -c '' 2>/dev/null; then
  python3 -m venv "$staging/env"
  "$staging/env/bin/python" -m pip --isolated --disable-pip-version-check install --quiet \
    --require-hashes --no-deps --only-binary=:all: -r "$lock"
  "$staging/env/bin/python" -m pip --isolated check
  rm -rf "$environment"
  mv "$staging/env" "$environment"
fi

{
  echo '#!/usr/bin/env bash'
  printf 'exec %q %q "$@"\n' "$environment/bin/python" "$root/scripts/vpnd-cli.py"
} > "$staging/vpnd"
chmod 755 "$staging/vpnd"
version="$("$staging/vpnd" --version)"
"$environment/bin/python" -c '
import sys
sys.path.insert(0, sys.argv[1])
from vpnd.commands.completions import write_man_pages
write_man_pages(sys.argv[2])
' "$root/vpnd/src" "$staging/man"

mv -f "$staging"/man/*.1 "$manuals/"
mv -f "$staging/vpnd" "$prefix/bin/vpnd"
echo "Installed $version from $root: $prefix/bin/vpnd"

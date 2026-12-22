#!/usr/bin/env bash
set -euo pipefail

root="$(cd "$(dirname "$0")/.." && pwd -P)"
scratch="$(mktemp -d "${TMPDIR:-/tmp}/vpnd-install-check.XXXXXX")"
scratch="$(cd "$scratch" && pwd -P)"
trap 'rm -rf "$scratch"' EXIT
prefix="$scratch/prefix"
mkdir "$scratch/home"

fail() { echo "vpnd install check: $1" >&2; exit 1; }
installed() { (cd "$scratch" && env -i HOME="$scratch/home" PATH="$PATH" PYTHONUTF8=1 "$prefix/bin/vpnd" "$@"); }

PREFIX="$prefix" bash "$root/scripts/install-vpnd.sh"
environments=("$prefix"/lib/vpnd/env-*)
[[ "${#environments[@]}" -eq 1 ]] || fail "expected one environment"
python="${environments[0]}/bin/python"

expected="$(python3 -c 'import sys, tomllib; print("vpnd", tomllib.load(open(sys.argv[1], "rb"))["project"]["version"])' "$root/vpnd/pyproject.toml")"
[[ "$(installed --version)" == "$expected" ]] || fail "version differs from vpnd/pyproject.toml"

env -i PATH="$PATH" "$python" - "$root/vpnd/requirements.txt" <<'PY' || fail "installed packages differ from the lock"
import importlib.metadata
import re
import sys

import jinja2, qrcode, tomli_w, yaml

for module in (jinja2, qrcode, tomli_w, yaml):
    assert module.__file__.startswith(sys.prefix + "/"), module.__file__


def normalize(name):
    return re.sub(r"[-_.]+", "-", name).lower()


with open(sys.argv[1]) as lock:
    pins = re.findall(r"^([A-Za-z0-9_.-]+)==([^\s\\]+)", lock.read(), re.MULTILINE)
locked = {normalize(name): version for name, version in pins}
installed = {normalize(item.metadata["Name"]): item.version for item in importlib.metadata.distributions()}
installed.pop("pip", None)
assert installed == locked, (installed, locked)
PY

for shell in bash zsh fish powershell; do
  installed completions "$shell" >/dev/null || fail "completions $shell failed"
done
installed --root "$root" --explain node provision >"$scratch/explain" 2>&1
grep -qF "make init" "$scratch/explain" || fail "node provision did not select its Make target"
installed --root "$root" ai-docs --out "$scratch/docs" >/dev/null
[[ -s "$scratch/docs/llms.txt" && -s "$scratch/docs/llms-full.txt" ]] || fail "ai-docs output is missing"
[[ -s "$prefix/share/man/man1/vpnd.1" && -s "$prefix/share/man/man1/vpnd-fleet-status.1" ]] || fail "man pages are missing"

PREFIX="$prefix" bash "$root/scripts/install-vpnd.sh" >/dev/null
[[ "$(installed --version)" == "$expected" ]] || fail "repeated installation broke the command"
echo "vpnd install check: OK"

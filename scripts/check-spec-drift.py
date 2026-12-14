#!/usr/bin/env python3
"""Warn when code changes but no spec that covers it changes.

Each spec in docs/specs/ declares its code on the line after the H1:
Covers: `path/glob`, ... ; `*` also matches `/`. A changed file that some
spec covers, with none of those specs changed, produces a warning. The
check never fails: a spec stays correct after a refactor that keeps
behaviour, so a human decides.

  python3 scripts/check-spec-drift.py --base origin/main   # diff base...HEAD
  python3 scripts/check-spec-drift.py PATH...              # given changed paths
"""

from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
from fnmatch import fnmatchcase
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
SPECS = REPO_ROOT / "docs" / "specs"
COVERS = re.compile(r"^Covers: (.+)$")
GLOB = re.compile(r"`([^`]+)`")


def coverage(root: Path = SPECS) -> dict[str, list[str]]:
    result = {}
    for spec in sorted(root.rglob("*.md")):
        if spec.name == "README.md":
            continue
        lines = spec.read_text().splitlines()
        match = COVERS.match(lines[2]) if len(lines) > 2 else None
        relative = spec.relative_to(REPO_ROOT).as_posix()
        result[relative] = GLOB.findall(match[1]) if match else []
    return result


def drift(changed: set[str], covered: dict[str, list[str]]) -> dict[str, list[str]]:
    result = {}
    for path in sorted(changed):
        owners = [spec for spec, globs in covered.items() if any(fnmatchcase(path, glob) for glob in globs)]
        if owners and not changed.intersection(owners):
            result[path] = owners
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--base", help="compare BASE...HEAD instead of the given paths")
    parser.add_argument("paths", nargs="*")
    args = parser.parse_args()
    if args.base:
        diff = subprocess.run(["git", "diff", "--name-only", f"{args.base}...HEAD"], cwd=REPO_ROOT,
                              capture_output=True, text=True, check=True)
        changed = set(diff.stdout.split())
    else:
        changed = set(args.paths)
    annotate = os.environ.get("GITHUB_ACTIONS") == "true"
    for path, owners in drift(changed, coverage()).items():
        message = f"{path} changed but its spec did not: {', '.join(owners)}"
        print(f"::warning file={path}::{message}" if annotate else f"spec drift: {message}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

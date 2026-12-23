#!/usr/bin/env python3
"""Refuse to deploy a commit that has no successful complete CI run on main."""

import json
import os
from pathlib import Path
import subprocess
import sys


RUNS = ("repos/po4yka/ripdpi-vpn-deploy/actions/workflows/ci.yml/runs"
        "?branch=main&status=success&per_page=100")
ROOT = Path(__file__).resolve().parents[1]
OVERRIDE = "DEPLOY_UNVERIFIED_SOURCE"


def output(command: list[str]) -> str:
    try:
        return subprocess.run(command, cwd=ROOT, capture_output=True, text=True, check=True, timeout=30).stdout
    except (OSError, subprocess.SubprocessError):
        raise ValueError(f"{command[0]} failed") from None


def verified_commits(document: object) -> list[str]:
    runs = document.get("workflow_runs") if isinstance(document, dict) else None
    if not isinstance(runs, list):
        raise ValueError("invalid GitHub API response")
    return [run["head_sha"] for run in runs
            if isinstance(run, dict) and isinstance(run.get("head_sha"), str)
            and run.get("event") in {"push", "workflow_dispatch"}
            and run.get("head_branch") == "main" and run.get("conclusion") == "success"]


def main() -> int:
    environments = os.environ.get("VERIFIED_SOURCE_ENV", "").split()
    if environments and all(name == "staging" or name.startswith(("staging-", "ci-")) for name in environments):
        print(f"verified source: not required for {' '.join(environments)}", file=sys.stderr)
        return 0
    try:
        head = output(["git", "rev-parse", "HEAD"]).strip()
        if os.environ.get(OVERRIDE) == head:
            print(f"verified source: WARNING: deploying unverified {head} by explicit override", file=sys.stderr)
            return 0
        commits = verified_commits(json.loads(output(["gh", "api", f"{RUNS}&head_sha={head}"])))
        if head in commits:
            print(f"verified source: {head} passed complete CI on main", file=sys.stderr)
            return 0
        reason = f"{head} has no successful complete CI run on main"
    except ValueError as error:
        reason = f"cannot verify this commit: {error}"
    print("deploy: refused, source commit has no verified CI run on main", file=sys.stderr)
    print(f"verified source: refused: {reason}. Wait for the main run or deploy an earlier verified commit. "
          f"In an emergency, set {OVERRIDE} to the full HEAD commit.", file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())

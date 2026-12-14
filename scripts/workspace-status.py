#!/usr/bin/env python3
"""Describe the caller's checkout using local Git metadata."""

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile


def environment() -> dict[str, str]:
    return {**{key: value for key, value in os.environ.items() if not key.startswith("GIT_")},
            "GIT_OPTIONAL_LOCKS": "0", "GIT_NO_LAZY_FETCH": "1"}


def git(cwd: Path, *args: str, check: bool = True, input: str | None = None) -> subprocess.CompletedProcess:
    command = ["git", "-c", "core.fsmonitor=false", "-c", "status.renameLimit=0", "-C", str(cwd), *args]
    options = {"capture_output": True, "text": True, "encoding": "utf-8", "errors": "surrogateescape",
               "env": environment(), "check": check, "timeout": 30}
    if input is None:
        return subprocess.run(command, **options)
    with tempfile.TemporaryFile(mode="w+b") as metadata:
        metadata.write(input.encode("utf-8", "surrogateescape"))
        metadata.seek(0)
        return subprocess.run(command, stdin=metadata, **options)


def reject_content_filters(root: Path) -> None:
    entries = git(root, "ls-files", "--stage", "-z").stdout.split("\0")
    if any(entry.startswith("160000 ") for entry in entries):
        raise ValueError("submodule status can execute child content filters")
    configured = git(root, "config", "--null", "--name-only", "--get-regexp",
                     r"^filter\..*\.(clean|process)$", check=False)
    if configured.returncode == 1:
        return
    configured.check_returncode()
    drivers = {key.removeprefix("filter.").rsplit(".", 1)[0]
               for key in configured.stdout.split("\0") if key}
    tracked = "".join(entry.partition("\t")[2] + "\0" for entry in entries if entry)
    attributes = git(root, "check-attr", "--stdin", "-z", "filter", input=tracked).stdout.split("\0")
    if drivers.intersection(attributes[2::3]):
        raise ValueError("active content filter requires external execution")


def summary() -> dict:
    cwd = Path.cwd()
    root = Path(git(cwd, "rev-parse", "--show-toplevel").stdout.removesuffix("\n"))
    head = git(root, "rev-parse", "--verify", "HEAD^{commit}").stdout.strip()
    branch = git(root, "symbolic-ref", "--quiet", "--short", "HEAD", check=False)
    shallow = git(root, "rev-parse", "--is-shallow-repository").stdout.strip() == "true"
    base = {"ref": "origin/main", "revision": None, "ahead": None, "behind": None}
    known_main = git(root, "rev-parse", "--verify", "refs/remotes/origin/main^{commit}", check=False)
    if known_main.returncode == 0:
        base["revision"] = known_main.stdout.strip()
    if base["revision"] and not shallow:
        ahead, behind = git(root, "rev-list", "--left-right", "--count", f"{head}...{base['revision']}").stdout.split()
        base.update(ahead=int(ahead), behind=int(behind))
    reject_content_filters(root)
    changes = {"staged": 0, "unstaged": 0, "untracked": 0}
    entries = iter(git(root, "status", "--porcelain=v1", "-z", "--renames", "--untracked-files=all").stdout.split("\0"))
    for entry in entries:
        if not entry:
            continue
        status = entry[:2]
        if status == "??":
            changes["untracked"] += 1
        else:
            changes["staged"] += status[0] != " "
            changes["unstaged"] += status[1] != " "
            if "R" in status or "C" in status:
                next(entries)
    return {
        "schema": 2, "cwd": str(cwd), "worktree": str(root), "head": head,
        "branch": branch.stdout.strip() if branch.returncode == 0 else None,
        "shallow": shallow, "known_main": base, "changes": changes,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true", help="emit the same summary as JSON")
    args = parser.parse_args()
    try:
        report = summary()
    except (OSError, subprocess.SubprocessError, ValueError, KeyError, StopIteration):
        print("workspace-status: checkout metadata unavailable", file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps(report, sort_keys=True))
    else:
        print(f"cwd: {json.dumps(report['cwd'])}\nworktree: {json.dumps(report['worktree'])}")
        branch = json.dumps(report['branch']) if report['branch'] else '(detached HEAD)'
        print(f"branch: {branch}\nHEAD: {report['head']}")
        base = report["known_main"]
        print(f"known main: {base['ref']} {base['revision'] or '(unavailable)'} (local; no fetch)")
        if report["shallow"]:
            print("divergence: unavailable (shallow history)")
        elif base["revision"]:
            print(f"divergence: ahead={base['ahead']} behind={base['behind']}")
        print("changes: " + " ".join(f"{key}={value}" for key, value in report["changes"].items()))
    return 0


if __name__ == "__main__":
    sys.exit(main())

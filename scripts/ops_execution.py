#!/usr/bin/env python3
"""Claim merged ops requests and record their receipts on the ops-receipts branch.

Usage:
  ops_execution.py pending --root OPS
  ops_execution.py claim   --root OPS --request ID --run RUN
  ops_execution.py record  --root OPS --request ID --run RUN --outcome success|failure|skipped
                           --environment ENV --run-url URL [--approver LOGIN]

OPS is a checkout of the ops repository at the merged commit; its `origin` remote
holds the `ops-receipts` branch. Every write is one new commit whose parent is the
branch tip that was read, pushed without force: a concurrent writer makes the push a
non-fast-forward and this command refuses instead of overwriting. The branch keeps
`state/<id>.json` (the claim: request digest, operation, targets, phase, outcome)
and `receipts/<id>/<run>.json` (one per run). Output is JSON; refusals print one
category on stderr and exit 1. Nothing here reads or writes a secret.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
from datetime import UTC, datetime

import yaml

BRANCH = "ops-receipts"
REF = f"refs/heads/{BRANCH}"
REQUEST_ID = re.compile(r"[a-z0-9][a-z0-9-]{2,62}")
RUN_ID = re.compile(r"[0-9]{1,20}(-[0-9]{1,4})?")
READ_ONLY = {"plan", "dry-run", "verify", "acceptance", "none"}
OUTCOMES = {"success", "failure", "skipped"}


class Refusal(Exception):
    """A claim or record that must not proceed; the message is the category."""


def git(root: str, *args: str, data: bytes | None = None, env: dict | None = None) -> str:
    result = subprocess.run(["git", "-C", root, *args], input=data, capture_output=True,
                            env={**os.environ, **(env or {})}, check=False)
    if result.returncode:
        raise Refusal("git-failed")
    return result.stdout.decode().strip()


def tip(root: str) -> str | None:
    """Fetch the receipts branch; None when it does not exist yet."""
    remote = subprocess.run(["git", "-C", root, "ls-remote", "--exit-code", "origin", REF],
                            capture_output=True, text=True, check=False)
    if remote.returncode == 2:
        return None
    if remote.returncode:
        raise Refusal("receipts-unreachable")
    git(root, "fetch", "--quiet", "--no-tags", "origin", f"+{REF}:refs/remotes/origin/{BRANCH}")
    return git(root, "rev-parse", f"refs/remotes/origin/{BRANCH}")


def read_state(root: str, base: str | None, request_id: str) -> dict | None:
    if base is None:
        return None
    shown = subprocess.run(["git", "-C", root, "show", f"{base}:state/{request_id}.json"],
                           capture_output=True, check=False)
    return json.loads(shown.stdout) if shown.returncode == 0 else None


def request(root: str, request_id: str) -> dict:
    if not REQUEST_ID.fullmatch(request_id):
        raise Refusal("invalid-request-id")
    path = f"requests/{request_id}.yaml"
    raw = subprocess.run(["git", "-C", root, "show", f"HEAD:{path}"], capture_output=True, check=False)
    if raw.returncode:
        raise Refusal("request-not-merged")
    document = yaml.safe_load(raw.stdout)
    if not isinstance(document, dict) or document.get("request_id") != request_id:
        raise Refusal("invalid-request")
    return {"request_id": request_id, "request_sha256": hashlib.sha256(raw.stdout).hexdigest(),
            "operation": document["operation"], "targets": list(document.get("targets") or [])}


def write(root: str, base: str | None, files: dict[str, dict], message: str) -> str:
    """Commit files on top of base and push without force; a moved tip refuses."""
    with tempfile.TemporaryDirectory() as directory:
        env = {"GIT_INDEX_FILE": os.path.join(directory, "index"),
               "GIT_AUTHOR_NAME": "ops-executor", "GIT_AUTHOR_EMAIL": "ops-executor@invalid",
               "GIT_COMMITTER_NAME": "ops-executor", "GIT_COMMITTER_EMAIL": "ops-executor@invalid"}
        if base:
            git(root, "read-tree", base, env=env)
        for path, value in files.items():
            blob = git(root, "hash-object", "-w", "--stdin", data=(json.dumps(value, indent=1, sort_keys=True) + "\n").encode())
            git(root, "update-index", "--add", "--cacheinfo", f"100644,{blob},{path}", env=env)
        tree = git(root, "write-tree", env=env)
        commit = git(root, "commit-tree", tree, *(["-p", base] if base else []), "-m", message, env=env)
    pushed = subprocess.run(["git", "-C", root, "push", "--quiet", "origin", f"{commit}:{REF}"],
                            capture_output=True, check=False)
    if pushed.returncode:
        raise Refusal("concurrent-update")
    return commit


def now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def pending(root: str) -> list[dict]:
    base = tip(root)
    listed = git(root, "ls-tree", "--name-only", "HEAD", "requests/")
    result = []
    for path in listed.splitlines():
        match = re.fullmatch(r"requests/(.+)\.yaml", path)
        if not match:
            continue
        state = read_state(root, base, match.group(1))
        if state and state.get("outcome") in ("success", "skipped"):
            continue
        result.append({**request(root, match.group(1)),
                       "phase": state.get("phase") if state else "new",
                       "outcome": state.get("outcome") if state else None})
    return result


def claim(root: str, request_id: str, run: str) -> dict:
    if not RUN_ID.fullmatch(run):
        raise Refusal("invalid-run-id")
    wanted = request(root, request_id)
    base = tip(root)
    state = read_state(root, base, request_id)
    if state:
        if state["request_sha256"] != wanted["request_sha256"]:
            raise Refusal("request-id-reused")
        if state.get("outcome") == "success":
            return {"decision": "skip", **wanted}
        if state.get("phase") == "running" and wanted["operation"] not in READ_ONLY:
            # A mutation that stopped before its record needs its durable result reconciled first.
            raise Refusal("interrupted-mutation-needs-reconciliation")
    claimed = {**wanted, "phase": "running", "outcome": None, "run": run, "claimed_at": now(),
               "attempts": (state or {}).get("attempts", 0) + 1, "ops_commit": git(root, "rev-parse", "HEAD")}
    write(root, base, {f"state/{request_id}.json": claimed}, f"claim {request_id} for run {run}")
    return {"decision": "run", **wanted}


def record(root: str, request_id: str, run: str, outcome: str, environment: str, run_url: str,
           approver: str | None) -> dict:
    if outcome not in OUTCOMES:
        raise Refusal("invalid-outcome")
    if not run_url.startswith("https://github.com/") or "@" in run_url or "?" in run_url:
        raise Refusal("invalid-run-url")
    wanted = request(root, request_id)
    base = tip(root)
    state = read_state(root, base, request_id)
    if not state or state.get("run") != run or state.get("phase") != "running":
        raise Refusal("no-matching-claim")
    if state["request_sha256"] != wanted["request_sha256"]:
        raise Refusal("request-id-reused")
    lock = git(root, "show", "HEAD:upstream.lock")
    public = re.search(r"^revision=([0-9a-f]{40})$", lock, re.MULTILINE)
    receipt = {**wanted, "run": run, "run_url": run_url, "environment": environment, "approver": approver,
               "ops_commit": git(root, "rev-parse", "HEAD"), "public_sha": public.group(1) if public else None,
               "outcome": outcome, "recorded_at": now()}
    finished = {**state, "phase": "done", "outcome": outcome, "finished_at": receipt["recorded_at"]}
    write(root, base, {f"state/{request_id}.json": finished, f"receipts/{request_id}/{run}.json": receipt},
          f"record {outcome} for {request_id} run {run}")
    return receipt


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("command", choices=("pending", "claim", "record"))
    parser.add_argument("--root", required=True)
    parser.add_argument("--request")
    parser.add_argument("--run")
    parser.add_argument("--outcome")
    parser.add_argument("--environment")
    parser.add_argument("--run-url")
    parser.add_argument("--approver")
    args = parser.parse_args(argv)
    try:
        if args.command == "pending":
            result: object = pending(args.root)
        elif args.command == "claim":
            result = claim(args.root, args.request or "", args.run or "")
        else:
            result = record(args.root, args.request or "", args.run or "", args.outcome or "",
                            args.environment or "", args.run_url or "", args.approver)
    except Refusal as refusal:
        print(f"ops_execution: {refusal}", file=sys.stderr)
        return 1
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

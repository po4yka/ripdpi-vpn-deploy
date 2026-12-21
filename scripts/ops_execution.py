#!/usr/bin/env python3
"""Claim merged ops requests and record their receipts on the ops-receipts branch.

Usage:
  ops_execution.py pending --root OPS
  ops_execution.py claim   --root OPS --request ID --run RUN [--preview-run PREVIEW_RUN]
  ops_execution.py previewed --root OPS --request ID --repository OWNER/REPO [--wait SECONDS]
  ops_execution.py record  --root OPS --request ID --run RUN --outcome success|failure
                           --environment ENV --run-url URL [--approver LOGIN]
  ops_execution.py scheduled --root OPS --run RUN --run-url URL --checks FILE

OPS is a checkout of the ops repository at the merged commit; its `origin` remote
holds the `ops-receipts` branch. Every write is one new commit whose parent is the
branch tip that was read, pushed without force: a concurrent writer makes the push a
non-fast-forward and this command refuses instead of overwriting. The branch keeps
`state/<id>.json` (the claim: request digest, operation, targets, phase, outcome)
and `receipts/<id>/<run>.json` (one per run); a scheduled run writes
`receipts/scheduled/<run>.json` with one entry per drift or verify check. Output is JSON; refusals print one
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
import time
from datetime import UTC, datetime

import yaml

BRANCH = "ops-receipts"
REF = f"refs/heads/{BRANCH}"
REQUEST_ID = re.compile(r"[a-z0-9][a-z0-9-]{2,62}")
RUN_ID = re.compile(r"[0-9]{1,20}")
TARGET = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,62}(/[A-Za-z0-9][A-Za-z0-9-]{0,62})?")
READ_ONLY = {"plan", "dry-run", "verify", "acceptance", "none"}
SAVED_PLAN = {"apply": "plan", "dns": "plan", "destroy": "destroy-plan"}
OUTCOMES = {"success", "failure"}
CHECKS = {"drift": "tofu-plan", "verify": "deploy-check"}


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
    path = f"state/{request_id}.json"
    if not git(root, "ls-tree", "--name-only", base, path):
        return None
    try:
        state = json.loads(git(root, "show", f"{base}:{path}"))
    except ValueError:
        raise Refusal("corrupt-state") from None
    if not isinstance(state, dict) or not isinstance(state.get("request_sha256"), str):
        raise Refusal("corrupt-state")
    return state


def request(root: str, request_id: str) -> dict:
    if not REQUEST_ID.fullmatch(request_id):
        raise Refusal("invalid-request-id")
    path = f"requests/{request_id}.yaml"
    raw = subprocess.run(["git", "-C", root, "show", f"HEAD:{path}"], capture_output=True, check=False)
    if raw.returncode:
        raise Refusal("request-not-merged")
    try:
        document = yaml.safe_load(raw.stdout)
    except yaml.YAMLError:
        raise Refusal("invalid-request") from None
    targets = document.get("targets") if isinstance(document, dict) else None
    if (not isinstance(document, dict) or document.get("request_id") != request_id
            or not isinstance(document.get("operation"), str) or not isinstance(targets, list)
            or not all(isinstance(target, str) and TARGET.fullmatch(target) for target in targets)):
        raise Refusal("invalid-request")
    wanted = {"request_id": request_id, "request_sha256": hashlib.sha256(raw.stdout).hexdigest(),
              "operation": document["operation"], "targets": targets}
    if "reconciles" in document:
        previous = document["reconciles"]
        if (not isinstance(previous, str) or not REQUEST_ID.fullmatch(previous)
                or previous == request_id or wanted["operation"] in READ_ONLY):
            raise Refusal("invalid-reconciliation")
        wanted["reconciles"] = previous
    if wanted["operation"] not in READ_ONLY:
        parameters = document.get("parameters", {})
        generation = [row for row in git(root, "ls-tree", "HEAD").splitlines()
                      if not row.endswith("\trequests")]
        inputs = [generation, wanted["operation"], sorted(targets), parameters]
        wanted["intent_sha256"] = hashlib.sha256(json.dumps(inputs, sort_keys=True).encode()).hexdigest()
    return wanted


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
        now_tip = subprocess.run(["git", "-C", root, "ls-remote", "origin", REF], capture_output=True, text=True, check=False)
        moved = now_tip.returncode == 0 and (now_tip.stdout.split() or [None])[0] != base
        raise Refusal("concurrent-update" if moved else "push-refused")
    return commit


def now() -> str:
    return datetime.now(UTC).isoformat(timespec="microseconds")


def pending(root: str) -> list[dict]:
    base = tip(root)
    listed = git(root, "ls-tree", "--name-only", "HEAD", "requests/")
    result, successes = [], {}
    for path in listed.splitlines():
        match = re.fullmatch(r"requests/(.+)\.yaml", path)
        if not match:
            continue
        try:
            wanted = request(root, match.group(1))
            state = read_state(root, base, match.group(1))
        except Refusal as refusal:
            result.append({"request_id": match.group(1), "refused": str(refusal)})
            continue
        if state and state["request_sha256"] != wanted["request_sha256"]:
            result.append({**wanted, "refused": "request-id-reused"})
            continue
        if state and state.get("outcome") == "success":
            if wanted.get("reconciles") and state.get("intent_sha256"):
                successes.setdefault(wanted["reconciles"], []).append(state)
            continue
        result.append({**wanted, "intent_sha256": state.get("intent_sha256") if state else None,
                       "phase": state.get("phase") if state else "new",
                       "outcome": state.get("outcome") if state else None,
                       "claimed_at": state.get("claimed_at") if state else None})
    for item in result:
        if "refused" in item or item["operation"] in READ_ONLY or not item.get("claimed_at"):
            continue
        later = [(entry["claimed_at"], entry["request_id"]) for entry in successes.get(item["request_id"], [])
                 if entry["claimed_at"] > item["claimed_at"] and entry["intent_sha256"] == item.get("intent_sha256")]
        if later:
            item["superseded_by"] = max(later)[1]
    return result


def claim(root: str, request_id: str, run: str, preview_run: str | None = None) -> dict:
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
        if wanted["operation"] not in READ_ONLY:
            raise Refusal("mutation-needs-reconciliation")
    if previous := wanted.get("reconciles"):
        prior = read_state(root, base, previous)
        if (not prior or prior.get("outcome") == "success"
                or prior["request_sha256"] != request(root, previous)["request_sha256"]
                or prior.get("intent_sha256") != wanted["intent_sha256"]):
            raise Refusal("reconciliation-mismatch")
    if preview_run is not None and not RUN_ID.fullmatch(preview_run):
        raise Refusal("invalid-preview-run")
    claimed = {**wanted, "phase": "running", "outcome": None, "run": run, "claimed_at": now(), "preview_run": preview_run,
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
    rerun = (state is not None and state.get("phase") == "done" and state.get("outcome") == "failure"
             and state.get("operation") in READ_ONLY)
    if not state or state.get("run") != run or not (state.get("phase") == "running" or rerun):
        raise Refusal("no-matching-claim")
    if state["request_sha256"] != wanted["request_sha256"]:
        raise Refusal("request-id-reused")
    if state.get("intent_sha256") != wanted.get("intent_sha256"):
        raise Refusal("inputs-changed-since-claim")
    receipt = {**wanted, "run": run, "run_url": run_url, "environment": environment, "approver": approver,
               **revisions(root), "preview_run": state.get("preview_run"), "outcome": outcome, "recorded_at": now()}
    if wanted["operation"] in {"issue-device", "revoke-device", "set-recipient", "rotate-credentials"}:
        receipt.update(stage="preparation", unverified=["merge", "deployment", "activation", "revocation"])
    finished = {**state, "phase": "done", "outcome": outcome, "finished_at": receipt["recorded_at"]}
    write(root, base, {f"state/{request_id}.json": finished, f"receipts/{request_id}/{run}.json": receipt},
          f"record {outcome} for {request_id} run {run}")
    return receipt


def revisions(root: str) -> dict:
    lock = git(root, "show", "HEAD:upstream.lock")
    public = re.search(r"^revision=([0-9a-f]{40})$", lock, re.MULTILINE)
    if not public:
        raise Refusal("missing-public-revision")
    return {"ops_commit": git(root, "rev-parse", "HEAD"), "public_sha": public.group(1)}


def merge_outcomes(requests: list[dict], jobs: list[dict]) -> dict[str, str]:
    """Require one successful job for each routed target in the current attempt."""
    expected = {}
    for item in requests:
        prefix = f"{item['job']} {item['request']}"
        names = ([prefix] if item["job"] in {"ops-secrets", "ops-delivery"}
                 else [f"{prefix} {target}" for target in item["targets"]])
        if not item["targets"] or len(set(item["targets"])) != len(item["targets"]):
            raise Refusal("invalid-route")
        expected[item["request"]] = names
    planned = {name for names in expected.values() for name in names}
    found = {}
    for job in jobs:
        if job["name"] not in planned and job["conclusion"] == "skipped":
            continue
        found.setdefault(job["name"], []).append(job["conclusion"])
    unexpected = found.keys() - planned
    return {key: "success" if not unexpected and all(found.get(name) == ["success"] for name in names)
            else "failure" for key, names in expected.items()}


def scheduled_targets(root: str) -> set[tuple[str, str]]:
    expected = set()
    for path in git(root, "ls-tree", "-r", "--name-only", "HEAD", "--", "config/tfvars", "config/deploy").splitlines():
        if match := re.fullmatch(r"config/tfvars/([a-z0-9-]+/[A-Za-z0-9][A-Za-z0-9-]*)\.tfvars", path):
            expected.add(("drift", match[1]))
        elif match := re.fullmatch(r"config/deploy/([A-Za-z0-9][A-Za-z0-9._-]{0,62})/extra-vars\.yml", path):
            expected.add(("verify", match[1]))
    if not expected:
        raise Refusal("invalid-checks")
    return expected


def scheduled(root: str, run: str, run_url: str, checks: object) -> dict:
    """Record one scheduled drift and verify run; any failed check makes the run a failure."""
    if not RUN_ID.fullmatch(run):
        raise Refusal("invalid-run")
    if not run_url.startswith("https://github.com/") or "@" in run_url or "?" in run_url:
        raise Refusal("invalid-run-url")
    if (not isinstance(checks, list)
            or not all(isinstance(item, dict) and set(item) == {"check", "target", "outcome"}
                       and isinstance(item["check"], str) and item["check"] in CHECKS
                       and isinstance(item["outcome"], str) and item["outcome"] in OUTCOMES
                       and isinstance(item["target"], str) and TARGET.fullmatch(item["target"]) for item in checks)):
        raise Refusal("invalid-checks")
    expected = scheduled_targets(root)
    found = {}
    for item in checks:
        found.setdefault((item["check"], item["target"]), []).append(item["outcome"])
    entries = [{"check": check, "target": target, "environment": CHECKS[check],
                "outcome": "success" if (check, target) in expected and found.get((check, target)) == ["success"] else "failure"}
               for check, target in sorted(expected | found.keys())]
    outcome = "success" if all(item["outcome"] == "success" for item in entries) else "failure"
    receipt = {"operation": "scheduled", "run": run, "run_url": run_url, "approver": "schedule", **revisions(root),
               "checks": entries, "outcome": outcome, "recorded_at": now()}
    write(root, tip(root), {f"receipts/scheduled/{run}.json": receipt}, f"record scheduled {outcome} run {run}")
    return receipt


def github(path: str) -> object:
    """One read of the GitHub REST API through gh; any failure is a refusal, never an empty answer."""
    done = subprocess.run(["gh", "api", path], capture_output=True, check=False)
    if done.returncode:
        raise Refusal("github-unavailable")
    try:
        return json.loads(done.stdout)
    except ValueError:
        raise Refusal("github-unavailable") from None


def previewed(root: str, request_id: str, repository: str, wait: float = 0) -> dict:
    """Prove that a merged mutation acts on the inputs its pull-request preview dry-ran or planned.

    The preview runs on the pull request's base configuration and names that base in each
    dry-run or plan job ("dry-run (<target> @ <sha>)", "plan (<target> @ <sha>)"). The latest
    preview of the pull request head must have covered every target on one base, and the merged
    tree must equal that base outside requests/; a config change merged after the preview
    therefore refuses the mutation. An apply or dns needs the encrypted saved plan of each target,
    an unexpired tofu-v2-plan-<provider>_<environment>-<bound sha256> artifact in that run; a
    destroy needs the "destroy-plan (<target> @ <sha>)" jobs and tofu-v2-destroy-plan-... artifacts.
    """
    if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repository):
        raise Refusal("invalid-repository")
    wanted = request(root, request_id)
    added = git(root, "log", "--format=%H", "-1", "HEAD", "--", f"requests/{request_id}.yaml")
    pulls = [pull for pull in github(f"repos/{repository}/commits/{added}/pulls")
             if isinstance(pull, dict) and pull.get("merged_at")] if added else []
    if len(pulls) != 1:
        raise Refusal("no-merged-pull-request")
    head = pulls[0]["head"]["sha"]
    deadline = time.monotonic() + wait
    while True:
        runs = [run for run in github(f"repos/{repository}/actions/runs?head_sha={head}&event=pull_request_target"
                                      "&per_page=100")["workflow_runs"] if run.get("name") == "pr-preview"]
        if not runs or runs[0].get("status") == "completed" or time.monotonic() >= deadline:
            break
        time.sleep(min(30.0, max(0.0, deadline - time.monotonic())))
    if runs and runs[0].get("status") != "completed":
        raise Refusal("preview-still-running")
    if not runs or runs[0].get("conclusion") != "success":
        raise Refusal("no-successful-preview")
    kind = SAVED_PLAN.get(wanted["operation"], "dry-run")
    bases = set()
    for job in github(f"repos/{repository}/actions/runs/{runs[0]['id']}/jobs?per_page=100")["jobs"]:
        match = re.fullmatch(rf"{kind} \((\S+) @ ([0-9a-f]{{40}})\)", str(job.get("name", "")))
        if match and match.group(1) in wanted["targets"] and job.get("conclusion") == "success":
            bases.add((match.group(1), match.group(2)))
    if {target for target, _ in bases} != set(wanted["targets"]) or len({base for _, base in bases}) != 1:
        raise Refusal("target-not-previewed")
    base = next(iter(bases))[1]
    if subprocess.run(["git", "-C", root, "merge-base", "--is-ancestor", base, "HEAD"], capture_output=True).returncode:
        raise Refusal("preview-base-not-merged")
    changed = [path for path in git(root, "diff", "--name-only", base, "HEAD").splitlines() if not path.startswith("requests/")]
    if changed:
        raise Refusal("inputs-changed-since-preview")
    proof = {**wanted, "preview_run": runs[0]["id"], "preview_base": base}
    if kind != "dry-run":
        artifacts = github(f"repos/{repository}/actions/runs/{runs[0]['id']}/artifacts?per_page=100")["artifacts"]
        proof["plans"] = {}
        for target in wanted["targets"]:
            name = re.compile(rf"tofu-v2-{kind}-{re.escape(target.replace('/', '_'))}-([0-9a-f]{{64}})")
            found = [(artifact["id"], match.group(1)) for artifact in artifacts
                     if (match := name.fullmatch(str(artifact.get("name", "")))) and not artifact.get("expired")]
            if len(found) != 1:
                raise Refusal("saved-plan-unavailable")
            proof["plans"][target] = {"artifact": found[0][0], "sha256": found[0][1]}
    return proof


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("command", choices=("pending", "claim", "record", "previewed", "scheduled"))
    parser.add_argument("--repository")
    parser.add_argument("--preview-run")
    parser.add_argument("--wait", type=float, default=0, help="seconds to wait for a preview that still runs")
    parser.add_argument("--root", required=True)
    parser.add_argument("--request")
    parser.add_argument("--run")
    parser.add_argument("--outcome")
    parser.add_argument("--environment")
    parser.add_argument("--run-url")
    parser.add_argument("--approver")
    parser.add_argument("--checks", help="JSON file with the scheduled run's check outcomes")
    args = parser.parse_args(argv)
    try:
        if args.command == "pending":
            result: object = pending(args.root)
        elif args.command == "claim":
            result = claim(args.root, args.request or "", args.run or "", args.preview_run)
        elif args.command == "previewed":
            result = previewed(args.root, args.request or "", args.repository or "", args.wait)
        elif args.command == "scheduled":
            try:
                with open(args.checks or "") as handle:
                    checks = json.load(handle)
            except (OSError, ValueError):
                raise Refusal("invalid-checks") from None
            result = scheduled(args.root, args.run or "", args.run_url or "", checks)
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

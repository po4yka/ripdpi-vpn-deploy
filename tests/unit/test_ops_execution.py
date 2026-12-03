"""Merged ops requests are claimed once and leave receipts on the ops-receipts branch."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

import ops_execution

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts/ops_execution.py"
RUN_URL = "https://github.com/example/ops/actions/runs/1"
LOCK = "repository=https://github.com/example/public\nrevision=" + "a" * 40 + "\n"


def git(cwd: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(cwd), *args], check=True, capture_output=True, text=True).stdout.strip()


def commit_request(clone: Path, request_id: str, operation: str, reason: str = "test") -> None:
    (clone / "requests").mkdir(exist_ok=True)
    (clone / "requests" / f"{request_id}.yaml").write_text(
        f"schema_version: 1\nrequest_id: {request_id}\noperation: {operation}\ntargets: [node-a]\nreason: {reason}\n")
    git(clone, "add", "-A")
    git(clone, "-c", "user.name=t", "-c", "user.email=t@invalid", "commit", "-qm", f"request {request_id}")


@pytest.fixture
def ops(tmp_path: Path) -> Path:
    remote = tmp_path / "remote.git"
    subprocess.run(["git", "init", "-q", "--bare", str(remote)], check=True)
    clone = tmp_path / "ops"
    subprocess.run(["git", "init", "-q", "-b", "main", str(clone)], check=True)
    git(clone, "remote", "add", "origin", str(remote))
    (clone / "upstream.lock").write_text(LOCK)
    commit_request(clone, "dry-run-node-a", "dry-run")
    commit_request(clone, "deploy-node-a", "deploy")
    return clone


def run(root: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(SCRIPT), args[0], "--root", str(root), *args[1:]],
                          capture_output=True, text=True, check=False)


def ok(root: Path, *args: str) -> dict | list:
    result = run(root, *args)
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


def record(root: Path, request_id: str, run_id: str, outcome: str = "success") -> subprocess.CompletedProcess:
    return run(root, "record", "--request", request_id, "--run", run_id, "--outcome", outcome,
               "--environment", "deploy-check", "--run-url", RUN_URL, "--approver", "owner")


def test_success_is_recorded_once_and_a_rerun_skips(ops):
    assert sorted(item["request_id"] for item in ok(ops, "pending")) == ["deploy-node-a", "dry-run-node-a"]
    assert ok(ops, "claim", "--request", "dry-run-node-a", "--run", "11")["decision"] == "run"
    recorded = record(ops, "dry-run-node-a", "11")
    assert recorded.returncode == 0, recorded.stderr

    receipt = json.loads(git(ops, "show", "origin/ops-receipts:receipts/dry-run-node-a/11.json"))
    assert (receipt["outcome"], receipt["targets"], receipt["public_sha"], receipt["environment"]) == (
        "success", ["node-a"], "a" * 40, "deploy-check")
    assert receipt["ops_commit"] == git(ops, "rev-parse", "HEAD")
    assert [item["request_id"] for item in ok(ops, "pending")] == ["deploy-node-a"]
    assert ok(ops, "claim", "--request", "dry-run-node-a", "--run", "12")["decision"] == "skip"


def test_interrupted_mutation_halts_but_read_only_request_reclaims(ops):
    ok(ops, "claim", "--request", "deploy-node-a", "--run", "21")
    refused = run(ops, "claim", "--request", "deploy-node-a", "--run", "22")
    assert refused.returncode == 1
    assert "interrupted-mutation-needs-reconciliation" in refused.stderr

    ok(ops, "claim", "--request", "dry-run-node-a", "--run", "21")
    assert ok(ops, "claim", "--request", "dry-run-node-a", "--run", "22")["decision"] == "run"
    state = json.loads(git(ops, "show", "origin/ops-receipts:state/dry-run-node-a.json"))
    assert (state["run"], state["attempts"]) == ("22", 2)
    # The superseded run can no longer record an outcome.
    assert "no-matching-claim" in record(ops, "dry-run-node-a", "21").stderr


def test_request_id_reuse_with_other_content_is_refused(ops):
    ok(ops, "claim", "--request", "dry-run-node-a", "--run", "31")
    commit_request(ops, "dry-run-node-a", "dry-run", reason="changed after the claim")
    refused = run(ops, "claim", "--request", "dry-run-node-a", "--run", "32")
    assert refused.returncode == 1
    assert "request-id-reused" in refused.stderr


def test_concurrent_writer_keeps_the_first_record(ops, tmp_path):
    other = tmp_path / "other"
    subprocess.run(["git", "clone", "-q", str(tmp_path / "remote.git"), str(other)], check=True)
    git(other, "fetch", "-q", str(ops), "main:main")
    git(other, "checkout", "-q", "main")
    ok(ops, "claim", "--request", "dry-run-node-a", "--run", "41")
    first = git(ops, "rev-parse", "origin/ops-receipts")

    # A writer that read the branch before the first claim pushes a non-fast-forward and is refused.
    with pytest.raises(ops_execution.Refusal, match="concurrent-update"):
        ops_execution.write(str(other), None, {"state/dry-run-node-a.json": {"run": "42"}}, "stale")
    assert git(ops, "ls-remote", "origin", "refs/heads/ops-receipts").split()[0] == first


@pytest.mark.parametrize("url", ["http://example.invalid/run", "https://token@github.com/x", "https://github.com/x?token=1"])
def test_receipt_refuses_token_bearing_or_foreign_run_urls(ops, url):
    ok(ops, "claim", "--request", "dry-run-node-a", "--run", "51")
    result = run(ops, "record", "--request", "dry-run-node-a", "--run", "51", "--outcome", "success",
                 "--environment", "deploy-check", "--run-url", url)
    assert result.returncode == 1
    assert "invalid-run-url" in result.stderr

"""Merged ops requests are claimed once and leave receipts on the ops-receipts branch."""

from __future__ import annotations

import json
import os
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
    assert "mutation-needs-reconciliation" in refused.stderr

    ok(ops, "claim", "--request", "dry-run-node-a", "--run", "21")
    assert ok(ops, "claim", "--request", "dry-run-node-a", "--run", "22")["decision"] == "run"
    state = json.loads(git(ops, "show", "origin/ops-receipts:state/dry-run-node-a.json"))
    assert (state["run"], state["attempts"]) == ("22", 2)
    assert "no-matching-claim" in record(ops, "dry-run-node-a", "21").stderr


@pytest.mark.parametrize("finish", [False, True], ids=["while-running", "after-success"])
def test_request_id_reuse_with_other_content_is_refused(ops, finish):
    ok(ops, "claim", "--request", "dry-run-node-a", "--run", "31")
    if finish:
        assert record(ops, "dry-run-node-a", "31").returncode == 0
    commit_request(ops, "dry-run-node-a", "dry-run", reason="changed after the claim")
    refused = run(ops, "claim", "--request", "dry-run-node-a", "--run", "32")
    assert refused.returncode == 1
    assert "request-id-reused" in refused.stderr
    listed = {item["request_id"]: item for item in ok(ops, "pending")}
    assert listed["dry-run-node-a"]["refused"] == "request-id-reused"


def test_rerun_of_the_same_run_replaces_its_failure_but_never_a_success(ops):
    ok(ops, "claim", "--request", "dry-run-node-a", "--run", "81")
    assert record(ops, "dry-run-node-a", "81", "failure").returncode == 0
    assert record(ops, "dry-run-node-a", "81", "success").returncode == 0
    state = json.loads(git(ops, "show", "origin/ops-receipts:state/dry-run-node-a.json"))
    assert (state["phase"], state["outcome"]) == ("done", "success")
    assert "no-matching-claim" in record(ops, "dry-run-node-a", "81", "failure").stderr
    assert "no-matching-claim" in record(ops, "dry-run-node-a", "82", "success").stderr


def test_failed_read_only_request_is_claimed_again_but_failed_mutation_is_not(ops):
    ok(ops, "claim", "--request", "dry-run-node-a", "--run", "61")
    assert record(ops, "dry-run-node-a", "61", "failure").returncode == 0
    assert ok(ops, "claim", "--request", "dry-run-node-a", "--run", "62")["decision"] == "run"

    ok(ops, "claim", "--request", "deploy-node-a", "--run", "61")
    assert record(ops, "deploy-node-a", "61", "failure").returncode == 0
    refused = run(ops, "claim", "--request", "deploy-node-a", "--run", "62")
    assert refused.returncode == 1
    assert "mutation-needs-reconciliation" in refused.stderr


def test_malformed_request_is_reported_without_hiding_the_others(ops):
    (ops / "requests/bad-target.yaml").write_text(
        "schema_version: 1\nrequest_id: bad-target\noperation: dry-run\ntargets: [-limit]\n")
    git(ops, "add", "-A")
    git(ops, "-c", "user.name=t", "-c", "user.email=t@invalid", "commit", "-qm", "bad request")
    listed = {item["request_id"]: item for item in ok(ops, "pending")}
    assert listed["bad-target"] == {"request_id": "bad-target", "refused": "invalid-request"}
    assert {"deploy-node-a", "dry-run-node-a"} <= set(listed)
    assert "invalid-request" in run(ops, "claim", "--request", "bad-target", "--run", "71").stderr


def test_concurrent_writer_keeps_the_first_record(ops, tmp_path):
    other = tmp_path / "other"
    subprocess.run(["git", "clone", "-q", str(tmp_path / "remote.git"), str(other)], check=True)
    git(other, "fetch", "-q", str(ops), "main:main")
    git(other, "checkout", "-q", "main")
    ok(ops, "claim", "--request", "dry-run-node-a", "--run", "41")
    first = git(ops, "rev-parse", "origin/ops-receipts")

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


def fake_gh(tmp_path: Path, monkeypatch, responses: dict) -> None:
    """GitHub is the external boundary: gh api answers from a fixed path map."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    (tmp_path / "gh.json").write_text(json.dumps(responses))
    (bin_dir / "gh").write_text(f"#!{sys.executable}\nimport json, sys\n"
                                f"answers = json.load(open({str(tmp_path / 'gh.json')!r}))\n"
                                "path = sys.argv[2]\nif path not in answers: sys.exit(1)\nanswer = answers[path]\n"
                                "if isinstance(answer, dict) and 'sequence' in answer:\n"
                                f"    count = __import__('pathlib').Path({str(tmp_path / 'gh.count')!r})\n"
                                "    seen = int(count.read_text()) if count.exists() else 0\n"
                                "    count.write_text(str(seen + 1))\n"
                                "    answer = answer['sequence'][min(seen, len(answer['sequence']) - 1)]\n"
                                "print(json.dumps(answer))\n")
    (bin_dir / "gh").chmod(0o755)
    monkeypatch.setenv("PATH", f"{bin_dir}:{os.environ['PATH']}")


def preview_answers(ops: Path, base: str, *, conclusion="success", jobs=None) -> dict:
    added = git(ops, "log", "--format=%H", "-1", "--", "requests/deploy-node-a.yaml")
    head = "c" * 40
    return {f"repos/example/ops/commits/{added}/pulls": [{"merged_at": "2026-12-03T00:00:00Z",
                                                         "base": {"sha": "f" * 40}, "head": {"sha": head}}],
            f"repos/example/ops/actions/runs?head_sha={head}&event=pull_request_target&per_page=100":
                {"workflow_runs": [{"id": 9, "name": "pr-preview", "status": "completed", "conclusion": conclusion}]},
            "repos/example/ops/actions/runs/9/jobs?per_page=100":
                {"jobs": jobs if jobs is not None else [{"name": f"dry-run (node-a @ {base})", "conclusion": "success"}]}}


def commit_config(ops: Path, text: str) -> None:
    (ops / "config").mkdir(exist_ok=True)
    (ops / "config/known_hosts").write_text(text)
    git(ops, "add", "-A")
    git(ops, "-c", "user.name=t", "-c", "user.email=t@invalid", "commit", "-qm", "config change")


@pytest.mark.parametrize(("change", "refusal"), [
    (None, None),
    ("config-after-request", "inputs-changed-since-preview"),
    ("config-before-merge", "inputs-changed-since-preview"),
    ("failed-preview", "no-successful-preview"),
    ("no-target-job", "target-not-previewed"),
    ("unnamed-base", "target-not-previewed"),
])
def test_mutation_acts_only_on_the_inputs_its_preview_dry_ran(ops, tmp_path, monkeypatch, change, refusal):
    previewed_base = git(ops, "rev-parse", "HEAD~1")
    if change == "config-before-merge":
        request_file = (ops / "requests/deploy-node-a.yaml").read_text()
        git(ops, "rm", "-q", "requests/deploy-node-a.yaml")
        commit_config(ops, "merged after the preview\n")
        (ops / "requests/deploy-node-a.yaml").write_text(request_file)
        git(ops, "add", "-A")
        git(ops, "-c", "user.name=t", "-c", "user.email=t@invalid", "commit", "-qm", "request after config")
    elif change == "config-after-request":
        commit_config(ops, "changed after the preview\n")
    jobs = {"no-target-job": [], "unnamed-base": [{"name": "dry-run (node-a)", "conclusion": "success"}]}.get(change)
    answers = preview_answers(ops, previewed_base, conclusion="failure" if change == "failed-preview" else "success",
                              jobs=jobs)
    fake_gh(tmp_path, monkeypatch, answers)
    result = run(ops, "previewed", "--request", "deploy-node-a", "--repository", "example/ops")
    if refusal is None:
        assert result.returncode == 0, result.stderr
        assert json.loads(result.stdout)["preview_run"] == 9
    else:
        assert result.returncode == 1 and refusal in result.stderr


@pytest.mark.parametrize(("operation", "kind"), [("apply", "plan"), ("destroy", "destroy-plan")])
@pytest.mark.parametrize(("change", "refusal"), [
    (None, None),
    ("dry-run-only", "target-not-previewed"),
    ("other-kind", "target-not-previewed"),
    ("other-kind-artifact", "saved-plan-unavailable"),
    ("unbound-artifact", "saved-plan-unavailable"),
    ("no-artifact", "saved-plan-unavailable"),
    ("expired", "saved-plan-unavailable"),
    ("other-root", "saved-plan-unavailable"),
])
def test_tofu_mutations_need_the_encrypted_plan_of_their_kind(ops, tmp_path, monkeypatch, operation, kind, change,
                                                              refusal):
    (ops / "requests/deploy-node-a.yaml").write_text(
        f"schema_version: 1\nrequest_id: deploy-node-a\noperation: {operation}\ntargets: [hetzner/prod]\nreason: test\n")
    git(ops, "add", "-A")
    git(ops, "-c", "user.name=t", "-c", "user.email=t@invalid", "commit", "-qm", f"{operation} request")
    digest = "d" * 64
    other = "plan" if kind == "destroy-plan" else "destroy-plan"
    job = {"dry-run-only": "dry-run", "other-kind": other}.get(change, kind)
    answers = preview_answers(ops, git(ops, "rev-parse", "HEAD~1"),
                              jobs=[{"name": f"{job} (hetzner/prod @ {git(ops, 'rev-parse', 'HEAD~1')})",
                                     "conclusion": "success"}])
    prefix = other if change == "other-kind-artifact" else kind
    version = "" if change == "unbound-artifact" else "v2-"
    name = f"tofu-{version}{prefix}-{'vultr' if change == 'other-root' else 'hetzner'}_prod-{digest}"
    answers["repos/example/ops/actions/runs/9/artifacts?per_page=100"] = {
        "artifacts": [] if change == "no-artifact" else [{"id": 77, "name": name, "expired": change == "expired"}]}
    fake_gh(tmp_path, monkeypatch, answers)
    result = run(ops, "previewed", "--request", "deploy-node-a", "--repository", "example/ops")
    if refusal is None:
        assert result.returncode == 0, result.stderr
        assert json.loads(result.stdout)["plans"] == {"hetzner/prod": {"artifact": 77, "sha256": digest}}
    else:
        assert result.returncode == 1 and refusal in result.stderr


def test_mutation_failure_is_never_replaced_and_receipt_names_its_preview(ops):
    assert ok(ops, "claim", "--request", "deploy-node-a", "--run", "91", "--preview-run", "9")["decision"] == "run"
    assert record(ops, "deploy-node-a", "91", "failure").returncode == 0
    receipt = json.loads(git(ops, "show", "origin/ops-receipts:receipts/deploy-node-a/91.json"))
    assert receipt["preview_run"] == "9"
    assert "no-matching-claim" in record(ops, "deploy-node-a", "91", "success").stderr


@pytest.mark.parametrize(("wait", "refusal"), [("0", "preview-still-running"), ("5", None)])
def test_a_merge_during_its_preview_waits_for_that_preview(ops, tmp_path, monkeypatch, wait, refusal):
    previewed_base = git(ops, "rev-parse", "HEAD~1")
    answers = preview_answers(ops, previewed_base)
    runs = next(path for path in answers if "head_sha=" in path)
    finished = answers[runs]["workflow_runs"][0]
    answers[runs] = {"sequence": [{"workflow_runs": [{**finished, "status": "in_progress", "conclusion": None}]},
                                  {"workflow_runs": [{**finished, "status": "completed"}]}]}
    fake_gh(tmp_path, monkeypatch, answers)
    result = run(ops, "previewed", "--request", "deploy-node-a", "--repository", "example/ops", "--wait", wait)
    if refusal:
        assert result.returncode == 1 and refusal in result.stderr
    else:
        assert result.returncode == 0, result.stderr


def test_a_later_success_of_the_same_mutation_reconciles_earlier_failures(ops):
    ok(ops, "claim", "--request", "deploy-node-a", "--run", "101")
    assert record(ops, "deploy-node-a", "101", "failure").returncode == 0
    commit_request(ops, "deploy-node-a-again", "deploy")
    commit_request(ops, "deploy-node-b", "deploy")
    (ops / "requests/deploy-node-b.yaml").write_text(
        "schema_version: 1\nrequest_id: deploy-node-b\noperation: deploy\ntargets: [node-b]\nreason: test\n")
    git(ops, "add", "-A")
    git(ops, "-c", "user.name=t", "-c", "user.email=t@invalid", "commit", "-qm", "node-b")
    listed = {item["request_id"]: item for item in ok(ops, "pending")}
    assert "superseded_by" not in listed["deploy-node-a"]

    ok(ops, "claim", "--request", "deploy-node-a-again", "--run", "102")
    assert record(ops, "deploy-node-a-again", "102", "success").returncode == 0
    listed = {item["request_id"]: item for item in ok(ops, "pending")}
    assert listed["deploy-node-a"]["superseded_by"] == "deploy-node-a-again"
    assert "superseded_by" not in listed["deploy-node-b"]
    assert "superseded_by" not in listed["dry-run-node-a"]


def test_a_success_for_another_device_does_not_reconcile_a_failure(ops):
    for name, device in (("recipient-phone", "phone"), ("recipient-tablet", "tablet"), ("recipient-phone-again", "phone")):
        (ops / f"requests/{name}.yaml").write_text(
            f"schema_version: 1\nrequest_id: {name}\noperation: set-recipient\ntargets: [node-a]\n"
            f"parameters:\n  device: {device}\n")
    git(ops, "add", "-A")
    git(ops, "-c", "user.name=t", "-c", "user.email=t@invalid", "commit", "-qm", "recipients")
    ok(ops, "claim", "--request", "recipient-phone", "--run", "111")
    assert record(ops, "recipient-phone", "111", "failure").returncode == 0
    ok(ops, "claim", "--request", "recipient-tablet", "--run", "112")
    assert record(ops, "recipient-tablet", "112", "success").returncode == 0
    listed = {item["request_id"]: item for item in ok(ops, "pending")}
    assert "superseded_by" not in listed["recipient-phone"]

    ok(ops, "claim", "--request", "recipient-phone-again", "--run", "113")
    assert record(ops, "recipient-phone-again", "113", "success").returncode == 0
    listed = {item["request_id"]: item for item in ok(ops, "pending")}
    assert listed["recipient-phone"]["superseded_by"] == "recipient-phone-again"


def test_scheduled_run_records_every_check_and_fails_on_any_failure(ops, tmp_path):
    checks = tmp_path / "checks.json"
    checks.write_text(json.dumps([{"check": "verify", "target": "node-a", "outcome": "success"},
                                  {"check": "drift", "target": "vultr/p2-vultr", "outcome": "failure"}]))
    receipt = ok(ops, "scheduled", "--run", "71", "--run-url", RUN_URL, "--checks", str(checks))

    stored = json.loads(git(ops, "show", "origin/ops-receipts:receipts/scheduled/71.json"))
    assert stored == receipt
    assert (stored["outcome"], stored["public_sha"], stored["ops_commit"]) == ("failure", "a" * 40, git(ops, "rev-parse", "HEAD"))
    assert [(item["check"], item["target"], item["environment"]) for item in stored["checks"]] == [
        ("drift", "vultr/p2-vultr", "tofu-plan"), ("verify", "node-a", "deploy-check")]


@pytest.mark.parametrize("checks", [[], [{"check": "deploy", "target": "node-a", "outcome": "success"}],
                                    [{"check": "verify", "target": "../x", "outcome": "success"}],
                                    [{"check": "verify", "target": "node-a", "outcome": "success", "secret": "x"}]])
def test_scheduled_run_refuses_malformed_checks(ops, tmp_path, checks):
    path = tmp_path / "checks.json"
    path.write_text(json.dumps(checks))
    result = run(ops, "scheduled", "--run", "72", "--run-url", RUN_URL, "--checks", str(path))
    assert result.returncode == 1
    assert "invalid-checks" in result.stderr

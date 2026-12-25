"""The ops repository refuses secrets and unreviewed public code before a job with credentials starts."""

from __future__ import annotations

import os
from pathlib import Path
import subprocess

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
WORKFLOWS = ROOT / "templates/ops-repo/.github/workflows"
PUBLIC = "https://github.com/po4yka/ripdpi-vpn-deploy.git"
PIN_STEP = "Require a pin from the public main branch"
LEAK = "AGE-SECRET-KEY-" + "1" + "QPZRY9X8GF2TVDW0S3JN54KHCE6MUA7L" * 2


def workflow(name):
    return yaml.safe_load((WORKFLOWS / f"{name}.yml").read_text())


def step(name, job, title):
    found, = [item for item in workflow(name)["jobs"][job]["steps"] if item.get("name") == title]
    return found["run"]


def git(directory, *args):
    return subprocess.run(["git", "-C", str(directory), "-c", "user.name=t", "-c", "user.email=t@example.invalid", *args],
                          check=True, capture_output=True, text=True).stdout.strip()


def commit(directory, name, text):
    (directory / name).write_text(text)
    git(directory, "add", "-A")
    git(directory, "commit", "-q", "-m", name)
    return git(directory, "rev-parse", "HEAD")


@pytest.fixture
def area(tmp_path):
    (tmp_path / "runner").mkdir()
    for name in ("upstream", "content"):
        (tmp_path / name).mkdir()
        git(tmp_path / name, "init", "-q", "-b", "main")
    env = {**os.environ, "RUNNER_TEMP": str(tmp_path / "runner"), "GIT_CONFIG_COUNT": "2",
           "GIT_CONFIG_KEY_0": f"url.file://{tmp_path / 'upstream'}.insteadOf", "GIT_CONFIG_VALUE_0": PUBLIC,
           "GIT_CONFIG_KEY_1": "protocol.file.allow", "GIT_CONFIG_VALUE_1": "always"}

    def bash(script, **extra):
        return subprocess.run(["bash", "-e", "-c", script], cwd=tmp_path, env={**env, **extra}, capture_output=True, text=True)
    return tmp_path, bash


@pytest.mark.parametrize("name,job,tree", [("content", "validate", "content"), ("scheduled", "targets", "ops")])
@pytest.mark.parametrize("pin", ["main", "old", "branch", "unknown", "loose"])
def test_pin_must_be_on_the_public_main_branch(area, name, job, tree, pin):
    directory, bash = area
    upstream = directory / "upstream"
    git(upstream, "config", "uploadpack.allowFilter", "true")
    git(upstream, "config", "uploadpack.allowAnySHA1InWant", "true")
    revisions = {"old": commit(upstream, "one", "1"), "unknown": "f" * 40, "loose": "main"}
    (upstream / ".github/actions/install-gitleaks").mkdir(parents=True)
    revisions["main"] = commit(upstream, ".github/actions/install-gitleaks/action.yml", "runs: {}")
    commit(upstream, "two", "2")
    git(upstream, "checkout", "-q", "-b", "side")
    revisions["branch"] = commit(upstream, "three", "3")
    git(upstream, "checkout", "-q", "main")
    (directory / tree).mkdir(exist_ok=True)
    (directory / tree / "upstream.lock").write_text(f"revision={revisions[pin]}\n")
    result = bash(step(name, job, PIN_STEP))
    assert (result.returncode == 0) is (pin == "main" or (pin == "old" and name == "scheduled")), result.stderr
    if pin == "old" and name == "content":
        assert "upstream.lock: revision is too old for this workflow" in result.stderr
    if pin in ("branch", "unknown"):
        assert "upstream.lock: revision is not on the public main branch" in result.stderr


SCAN_STEP = "Refuse secrets in every commit"


def scan(area, base, head):
    directory, bash = area
    if not (directory / "public").exists():
        (directory / "public").symlink_to(ROOT)
    result = bash(step("content", "validate", SCAN_STEP), BASE=base, HEAD=head)
    assert "QPZRY9" not in result.stdout + result.stderr and "MUA7L" not in result.stdout + result.stderr
    return result


@pytest.mark.parametrize("case", ["clean", "removed-again", "inline-allow", "binary-attribute", "merge-commit",
                                  "before-range", "unknown-base"])
def test_every_new_commit_is_scanned_without_printing_the_secret(area, case):
    content = area[0] / "content"
    base = commit(content, "old.txt", LEAK if case == "before-range" else "note")
    if case == "binary-attribute":
        commit(content, ".gitattributes", "* -diff")
    if case == "merge-commit":
        git(content, "checkout", "-q", "-b", "side")
        commit(content, "side.txt", "side")
        git(content, "checkout", "-q", "main")
        commit(content, "main.txt", "main")
        git(content, "merge", "-q", "--no-commit", "side")
    if case in ("removed-again", "inline-allow", "binary-attribute", "merge-commit"):
        commit(content, "note.txt", LEAK + (" # gitleaks:allow" if case == "inline-allow" else ""))
    head = commit(content, "note.txt", "clean")
    result = scan(area, "f" * 40 if case == "unknown-base" else base, head)
    assert (result.returncode == 0) is (case in ("clean", "before-range")), result.stderr
    if case not in ("clean", "before-range", "unknown-base"):
        assert "secret: note.txt:age-secret-key:1 in commit " in result.stdout


def test_a_later_push_does_not_forget_a_secret_on_main(area):
    content = area[0] / "content"
    commit(content, "note.txt", LEAK)
    head = commit(content, "other.txt", "unrelated")
    assert workflow("merge-execute")["jobs"]["content"]["with"] == {"head": "${{ github.sha }}"}
    assert scan(area, "", head).returncode != 0
    head = commit(content, ".gitleaksignore", "note.txt:age-secret-key:1\n")
    assert scan(area, "", head).returncode == 0


def test_encrypted_documents_pass_the_public_rules(area):
    directory, bash = area
    content = directory / "content"
    (directory / "public").symlink_to(ROOT)
    base = commit(content, "README.md", "note")
    for path in sorted((ROOT / "templates/ops-repo").rglob("*")):
        if path.is_file():
            target = content / path.relative_to(ROOT / "templates/ops-repo")
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(path.read_bytes())
    value = "ENC[AES256_GCM,data:c3ludGhldGljLXZhbHVl,iv:c3ludGhldGljLWl2LXZhbHVl,tag:c3ludGhldGljLXRhZw==,type:str]"
    head = commit(content, "prod.secrets.sops.yaml", f"xray:\n  clients:\n    - uuid: {value}\n      password: {value}\n"
                  f"snell_secrets:\n  psk: {value}\nsops:\n  mac: {value}\n")
    result = bash(step("content", "validate", SCAN_STEP), BASE=base, HEAD=head)
    assert result.returncode == 0, result.stdout + result.stderr


def test_content_check_holds_no_secret_and_gates_every_credentialed_push_job():
    text = (WORKFLOWS / "content.yml").read_text()
    assert "secrets." not in text and "environment:" not in text
    steps = workflow("content")["jobs"]["validate"]["steps"]
    order = [item.get("name") or item["uses"] for item in steps]
    assert order.index(PIN_STEP) < order.index("./public/.github/actions/install-gitleaks")
    trusted, reviewed = steps[0], steps[1]
    assert "ref" not in trusted["with"] and trusted["with"]["path"] == "ops"
    assert reviewed["with"]["ref"] == "${{ inputs.head }}" and reviewed["with"]["fetch-depth"] == 0
    for name in ("pr-preview", "merge-execute"):
        assert workflow(name)["jobs"]["content"]["uses"] == "./.github/workflows/content.yml"
    preview = workflow("pr-preview")["jobs"]
    assert preview["classify"]["needs"] == "content"
    assert all(job["needs"] == "classify" for name, job in preview.items() if name not in ("content", "classify"))
    jobs = workflow("merge-execute")["jobs"]
    assert jobs["route"]["needs"] == "content"
    assert all("route" in job["needs"] for name, job in jobs.items() if name not in ("content", "route"))
    scheduled = workflow("scheduled")["jobs"]
    assert all("targets" in job["needs"] for name, job in scheduled.items() if name != "targets")

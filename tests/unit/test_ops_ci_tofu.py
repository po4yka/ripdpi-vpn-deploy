"""The CI tofu runner keeps a preview plan encrypted and applies only the plan whose digest was approved."""

from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts/ops-ci-tofu.sh"
PLAN = b"saved plan bytes\x00\n\xff"


def envelope(kind, target):
    return f"tofu-v2 {kind} {target}\n".encode() + PLAN


MAKEFILE = """\
init:
\t@echo initialized
plan:
\t@printf 'saved plan bytes\\000\\n\\377' > "$(TF_PLAN_FILE)"; echo "Terraform policy check: 4 passed"
\t@echo "$(PROVIDER)/$(ENV):$$(sha256sum "$(TF_PLAN_FILE)" | cut -d ' ' -f 1)" > "$(TF_PLAN_APPROVAL_FILE)"
apply:
\t@test "$(TF_PLAN_APPROVAL)" = "$(PROVIDER)/$(ENV):$$(sha256sum "$(TF_PLAN_FILE)" | cut -d ' ' -f 1)"
\t@cp "$(TF_PLAN_FILE)" "$$APPLIED"; echo "Apply complete! Resources: 0 added, 1 changed, 0 destroyed."
destroy:
\t@case "$(word 1,$(DESTROY_ARGS))" in \\
\t  --save-plan) printf 'saved plan bytes\\000\\n\\377' > "$(word 2,$(DESTROY_ARGS))"; echo "saved the destroy plan of prod (vpn.test)" ;; \\
\t  --apply-saved-plan) cp "$(word 2,$(DESTROY_ARGS))" "$$DESTROYED"; echo "Destroy complete! Resources: 2 destroyed." ;; \\
\t  *) exit 9 ;; \\
\tesac
"""


@pytest.fixture
def workspace(tmp_path: Path) -> dict:
    public = tmp_path / "ws/public"
    (public / "scripts").mkdir(parents=True)
    (tmp_path / "ws/ops").mkdir()
    (public / "Makefile").write_text(MAKEFILE)
    show = public / "scripts/terraform-env.sh"
    show.write_text('#!/bin/sh\necho \'{"resource_changes": [{"change": {"actions": ["update"]}}]}\'\n')
    show.chmod(0o755)
    subprocess.run(["age-keygen", "-o", str(tmp_path / "key")], check=True, capture_output=True)
    recipient = subprocess.run(["age-keygen", "-y", str(tmp_path / "key")], check=True, capture_output=True,
                               text=True).stdout.strip()
    (tmp_path / "runner").mkdir()
    env = {**os.environ, "GITHUB_WORKSPACE": str(tmp_path / "ws"), "RUNNER_TEMP": str(tmp_path / "runner"),
           "GITHUB_STEP_SUMMARY": str(tmp_path / "summary.md"), "PLAN_AGE_RECIPIENT": recipient,
           "PLAN_AGE_KEY": (tmp_path / "key").read_text(), "APPLIED": str(tmp_path / "applied"),
           "DESTROYED": str(tmp_path / "destroyed")}
    return {"env": env, "tmp": tmp_path}


def run(workspace: dict, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run([str(SCRIPT), *args], env=workspace["env"], capture_output=True, text=True, check=False)


def test_plan_prints_the_digest_of_the_bound_plan_it_encrypted(workspace):
    encrypted = workspace["tmp"] / "plan.age"
    result = run(workspace, "plan", "hetzner/prod", str(encrypted))
    assert result.returncode == 0, result.stderr
    expected = envelope("plan", "hetzner/prod")
    assert result.stdout.strip() == hashlib.sha256(expected).hexdigest()
    assert PLAN not in encrypted.read_bytes()
    decrypted = subprocess.run(["age", "-d", "-i", str(workspace["tmp"] / "key"), str(encrypted)],
                               check=True, capture_output=True).stdout
    assert decrypted == expected
    summary = (workspace["tmp"] / "summary.md").read_text()
    assert "### Plan hetzner/prod" in summary and "- update: 1" in summary and "4 passed" in summary
    assert not (workspace["tmp"] / "runner/ops-tofu").exists()


CHANGES = [
    {"address": "hcloud_firewall.vpn", "change": {"actions": ["update"], "after": {"label": "synthetic-value"}}},
    {"address": 'cloudflare_record.edge["www`x\n"]', "change": {"actions": ["create"]}},
    {"address": "hcloud_server.vpn", "change": {"actions": ["delete", "create"], "after": {"user_data": "synthetic-value"},
                                                "replace_paths": [["user_data"], ["network", 0, "ip"]]}},
    {"address": "hcloud_ssh_key.admin", "change": {"actions": ["no-op"]}},
    {"address": "hcloud_ssh_key.old", "change": {"actions": ["create", "forget"]}},
    {"address": "hcloud_volume.data", "change": {"actions": ["delete"], "before": {"name": "synthetic-value"}}},
]


@pytest.mark.parametrize("event", ['{"repository": {"private": true}}', '{"repository": {"private": false}}', "{}", None])
def test_plan_names_resources_only_in_a_private_repository(workspace, event):
    plan = workspace["tmp"] / "plan.json"
    plan.write_text(json.dumps({"resource_changes": CHANGES}))
    show = workspace["tmp"] / "ws/public/scripts/terraform-env.sh"
    show.write_text(f"#!/bin/sh\ncat '{plan}'\n")
    workspace["env"].pop("GITHUB_EVENT_PATH", None)
    if event is not None:
        (workspace["tmp"] / "event.json").write_text(event)
        workspace["env"]["GITHUB_EVENT_PATH"] = str(workspace["tmp"] / "event.json")
    result = run(workspace, "plan", "hetzner/prod", str(workspace["tmp"] / "plan.age"))
    assert result.returncode == 0, result.stderr
    summary = (workspace["tmp"] / "summary.md").read_text()
    assert "- delete/create: 1" in summary and "- no-op: 1" in summary
    assert "synthetic-value" not in summary and "hcloud_ssh_key.admin" not in summary
    rows = [line for line in summary.splitlines() if line.startswith("- ") and "`" in line]
    if event is not None and "true" in event:
        assert rows == ["- delete/create `hcloud_server.vpn` (forced by `network.0.ip`, `user_data`)",
                        "- create/forget `hcloud_ssh_key.old`",
                        "- delete `hcloud_volume.data`",
                        '- create `cloudflare_record.edge["www?x?"]`',
                        "- update `hcloud_firewall.vpn`"]
    else:
        assert rows == [] and "Resource names are listed only in a private repository." in summary


def test_preview_rejects_change_after_policy_review(workspace):
    encrypted = workspace["tmp"] / "plan.age"
    (workspace["tmp"] / "ws/public/Makefile").write_text(
        MAKEFILE.replace("apply:\n", '\t@echo changed > "$(TF_PLAN_FILE)"\napply:\n')
    )
    result = run(workspace, "plan", "hetzner/prod", str(encrypted))
    assert result.returncode != 0 and "differs from the policy review" in result.stderr
    assert not encrypted.exists()


def test_unbound_plan_is_refused_before_initializing_the_backend(workspace):
    encrypted = workspace["tmp"] / "plan.age"
    subprocess.run(["age", "-r", workspace["env"]["PLAN_AGE_RECIPIENT"], "-o", str(encrypted)],
                   input=PLAN, check=True)
    result = run(workspace, "apply", "upcloud/prod", str(encrypted), hashlib.sha256(PLAN).hexdigest())
    assert result.returncode == 1 and "context" in result.stderr
    assert not (workspace["tmp"] / "ws/public/.fleet.mk").exists()
    assert not (workspace["tmp"] / "applied").exists()


@pytest.mark.parametrize(("preview", "mode", "effect", "other", "done"), [
    ("plan", "apply", "applied", "destroyed", "Apply complete!"),
    ("destroy-plan", "destroy", "destroyed", "applied", "Destroy complete!"),
])
@pytest.mark.parametrize("approved", [True, False], ids=["approved", "changed"])
def test_apply_and_destroy_run_only_the_approved_plan(workspace, approved, preview, mode, effect, other, done):
    encrypted = workspace["tmp"] / "plan.age"
    planned = run(workspace, preview, "upcloud/prod", str(encrypted))
    assert planned.returncode == 0, planned.stderr
    expected = envelope(preview, "upcloud/prod")
    assert planned.stdout.strip() == hashlib.sha256(expected).hexdigest()
    assert PLAN not in encrypted.read_bytes()
    digest = hashlib.sha256(expected if approved else b"another plan").hexdigest()
    result = run(workspace, mode, "upcloud/prod", str(encrypted), digest)
    assert not (workspace["tmp"] / other).exists()
    if approved:
        assert result.returncode == 0, result.stdout + result.stderr
        assert (workspace["tmp"] / effect).read_bytes() == PLAN
        assert done in (workspace["tmp"] / "summary.md").read_text()
    else:
        assert result.returncode == 1
        assert "differs from the approved one" in result.stdout
        assert not (workspace["tmp"] / effect).exists()


@pytest.mark.parametrize(("preview", "mode", "target"), [
    ("plan", "apply", "upcloud/staging"),
    ("plan", "apply", "vultr/prod"),
    ("plan", "destroy", "upcloud/prod"),
    ("destroy-plan", "apply", "upcloud/prod"),
    ("destroy-plan", "destroy", "upcloud/staging"),
])
def test_same_key_and_digest_cannot_authorize_another_context(workspace, preview, mode, target):
    encrypted = workspace["tmp"] / "plan.age"
    planned = run(workspace, preview, "upcloud/prod", str(encrypted))
    assert planned.returncode == 0, planned.stderr
    result = run(workspace, mode, target, str(encrypted), planned.stdout.strip())
    assert result.returncode != 0 and "context" in result.stderr
    assert not (workspace["tmp"] / "applied").exists()
    assert not (workspace["tmp"] / "destroyed").exists()
    assert not (workspace["tmp"] / "runner/ops-tofu").exists()


@pytest.mark.parametrize("args", [
    ["plan", "hetzner"], ["plan", "../prod"], ["apply", "hetzner/prod", "plan.age"],
    ["apply", "hetzner/prod", "plan.age", "abc"], ["destroy", "hetzner/prod"],
    ["destroy-plan", "hetzner/prod", "plan.age", "abc"], ["delete", "hetzner/prod"],
])
def test_usage_errors_touch_nothing(workspace, args):
    result = run(workspace, *args)
    assert result.returncode == 2 and "usage" in result.stderr
    assert not (workspace["tmp"] / "ws/public/.fleet.mk").exists()


@pytest.mark.parametrize("mode", ["plan", "destroy-plan"])
def test_preview_uploads_the_bound_plan_under_its_reviewed_name(workspace, mode):
    workflow = yaml.safe_load((ROOT / "templates/ops-repo/.github/workflows/pr-preview.yml").read_text())
    steps = workflow["jobs"]["plan"]["steps"]
    preview = next(step for step in steps if step.get("id") == "plan")
    output = workspace["tmp"] / "output"
    root = workspace["tmp"] / "ws"
    (root / "public/scripts/ops-ci-tofu.sh").symlink_to(SCRIPT)
    env = dict(workspace["env"], TARGET="upcloud/prod", MODE=mode, GITHUB_OUTPUT=str(output))
    subprocess.run(["bash", "-eu", "-c", preview["run"]], cwd=root, env=env, check=True, capture_output=True)
    digest = hashlib.sha256(envelope(mode, "upcloud/prod")).hexdigest()
    name = f"tofu-v2-{mode}-upcloud_prod-{digest}"
    assert output.read_text() == f"artifact={name}\n"
    encrypted = workspace["tmp"] / "runner/saved-plan" / f"{name}.age"
    assert encrypted.read_bytes().startswith(b"age-encryption.org/v1")


def test_every_tofu_job_installs_the_pinned_conftest_before_the_policy_check():
    pinned = re.search(r'^conftest = "([^"]+)"$', (ROOT / "mise.toml").read_text(), re.MULTILINE)[1]
    action = yaml.safe_load((ROOT / ".github/actions/install-conftest/action.yml").read_text())
    assert action["runs"]["steps"][0]["env"]["CONFTEST_VERSION"] == pinned
    jobs = []
    for name in ("pr-preview.yml", "merge-execute.yml", "scheduled.yml"):
        workflow = yaml.safe_load((ROOT / "templates/ops-repo/.github/workflows" / name).read_text())
        for job_name, job in workflow["jobs"].items():
            steps = job.get("steps", [])
            runs = [index for index, step in enumerate(steps) if "ops-ci-tofu.sh" in step.get("run", "")]
            if runs:
                installs = [index for index, step in enumerate(steps)
                            if step.get("uses") == "./public/.github/actions/install-conftest"]
                assert installs and installs[0] < runs[0], f"{name}:{job_name}"
                jobs.append(f"{name}:{job_name}")
    assert sorted(jobs) == ["merge-execute.yml:apply", "merge-execute.yml:plan", "pr-preview.yml:plan", "scheduled.yml:drift"]


@pytest.mark.parametrize(("actions", "drifted"), [(["update"], True), (["no-op"], False), (["read"], False)])
def test_drift_fails_on_any_change_and_names_the_root(workspace, actions, drifted):
    show = workspace["tmp"] / "ws/public/scripts/terraform-env.sh"
    show.write_text(f"#!/bin/sh\necho '{json.dumps({'resource_changes': [{'change': {'actions': actions}}]})}'\n")
    result = run(workspace, "drift", "hetzner/prod")
    assert result.returncode == int(drifted), result.stderr
    summary = (workspace["tmp"] / "summary.md").read_text()
    assert ("drift in hetzner/prod: 1 resource changes" in summary) is drifted
    assert not (workspace["tmp"] / "runner/ops-tofu").exists()

"""Credentialed deploy workflows must gate on environment approval and env-indirect secrets."""

from pathlib import Path
import json
import re
import runpy
import subprocess

import pytest
import yaml


ROOT = Path(__file__).resolve().parents[2]
WORKFLOW_DIR = ROOT / ".github/workflows"
WORKFLOWS = ("real-vps-deploy.yml", "transport-reachability-matrix.yml", "ci-disposable-deploy.yml",
             "ci-disposable-orphan-sweep.yml")
DIRECT = {"ci-disposable-deploy.yml", "ci-disposable-orphan-sweep.yml"}
UNATTENDED = "github.event_name == 'schedule' && vars.CI_REAL_DEPLOY_UNATTENDED == 'true' && "
SELECTED = "'ci-real-deploy-scheduled' || 'ci-real-deploy'"
GATE_ENVIRONMENTS = {
    "ci-disposable-deploy.yml": f"${{{{ {UNATTENDED}vars.CI_ORPHAN_SWEEP_APPLY == 'true' && {SELECTED} }}}}",
    "ci-disposable-orphan-sweep.yml": f"${{{{ {UNATTENDED}{SELECTED} }}}}",
}
REVIEWERS = {"protection_rules": [{"type": "required_reviewers", "reviewers": [
    {"type": "User", "reviewer": {"id": 1}},
]}]}
BASE = "repos/po4yka/ripdpi-vpn-deploy/environments"
VARIABLES = "repos/po4yka/ripdpi-vpn-deploy/actions/variables?per_page=30"


def _workflow_documents():
    for name in WORKFLOWS:
        yield name, yaml.safe_load((WORKFLOW_DIR / name).read_text())


def test_credentialed_jobs_reference_the_protected_environment():
    for name, document in _workflow_documents():
        jobs = document["jobs"]
        credentialed = [
            job for job in jobs.values()
            if "uses" not in job and re.search(r"\$\{\{\s*secrets[.\[]", json.dumps(job))
        ]
        if name not in DIRECT:
            calls = [job for job in jobs.values() if "uses" in job]
            assert calls and all(job["uses"] == "./.github/workflows/ci-disposable-deploy.yml" for job in calls)
            assert not credentialed
        else:
            assert credentialed, f"{name} has no credential-bearing job to gate"
        for job in credentialed:
            assert job.get("environment") == GATE_ENVIRONMENTS[name]


def test_callers_pass_every_environment_secret_by_name():
    documents = dict(_workflow_documents())
    shared = documents["ci-disposable-deploy.yml"]
    declared = shared[True]["workflow_call"]["secrets"]
    assert all(options == {"required": True} for options in declared.values())
    assert set(declared) == set(re.findall(r"secrets\.(\w+)", json.dumps(shared["jobs"])))
    for name in ("real-vps-deploy.yml", "transport-reachability-matrix.yml"):
        [call] = [job for job in documents[name]["jobs"].values() if "uses" in job]
        assert call["secrets"] == {secret: f"${{{{ secrets.{secret} }}}}" for secret in declared}


def test_only_scheduled_runs_replace_a_waiting_run():
    scheduled = "${{ github.event_name == 'schedule' }}"
    documents = dict(_workflow_documents())
    deploy = documents["ci-disposable-deploy.yml"]["jobs"]["deploy"]["concurrency"]
    assert deploy == {
        "group": "disposable-${{ github.event_name == 'schedule' && 'scheduled-' || '' }}"
                 "${{ inputs.distro }}-${{ inputs.profile }}",
        "cancel-in-progress": scheduled,
    }
    sweep = documents["ci-disposable-orphan-sweep.yml"]["jobs"]["sweep"]["concurrency"]
    assert sweep == {"group": "ci-disposable-orphan-sweep-${{ github.event_name }}", "cancel-in-progress": scheduled}


def test_no_secret_is_expanded_inside_run_blocks():
    for name, document in _workflow_documents():
        steps = [step for job in document["jobs"].values() for step in job.get("steps", [])]
        assert steps or any(job.get("uses") == "./.github/workflows/ci-disposable-deploy.yml"
                            for job in document["jobs"].values())
        for index, step in enumerate(steps):
            run = step.get("run")
            if run is None:
                continue
            assert not re.search(r"\$\{\{\s*secrets[.\[]", run), (
                f"{name} step #{index} ({step.get('name', 'unnamed')}) interpolates "
                "a secret into run: text; pass it through step-level env: instead"
            )


def test_fork_short_circuit_is_retained():
    for name, document in _workflow_documents():
        if name == "ci-disposable-deploy.yml":
            guard = document["jobs"]["deploy"]["steps"][1]
            assert "github.event.pull_request.head.repo.full_name != github.repository" in guard["env"]["FORK"]
            assert 'test "$FORK" != true' in guard["run"]
        elif name == "ci-disposable-orphan-sweep.yml":
            assert set(document[True]) == {"schedule", "workflow_dispatch"}
        else:
            first = document["jobs"]["selection" if name.startswith("transport") else "deploy"]
            assert "github.event.pull_request.head.repo.full_name == github.repository" in first["if"]


@pytest.mark.parametrize("rules,expected", [
    ([], False),
    ([{"type": "wait_timer", "wait_timer": 5}], False),
    ([{"type": "required_reviewers", "reviewers": []}], False),
    ([{"type": "required_reviewers", "reviewers": [{"type": "User", "reviewer": {"id": 1}}]}], True),
])
def test_live_environment_contract_requires_a_real_reviewer(rules, expected):
    module = runpy.run_path(str(ROOT / "scripts/check-ci-deploy-gate.py"))
    assert module["has_required_reviewer"]({"protection_rules": rules}) is expected


@pytest.mark.parametrize("result", [
    subprocess.CompletedProcess([], 1, "", "private API diagnostics"),
    subprocess.CompletedProcess([], 0, "not-json", ""),
    subprocess.CompletedProcess([], 0, '{"protection_rules": []}', ""),
])
def test_live_environment_check_fails_closed_and_redacts_errors(monkeypatch, capsys, result):
    module = runpy.run_path(str(ROOT / "scripts/check-ci-deploy-gate.py"))
    monkeypatch.setattr(module["subprocess"], "run", lambda *args, **kwargs: result)
    assert module["main"]() != 0
    output = capsys.readouterr()
    assert "private API diagnostics" not in output.out + output.err


def _respond(monkeypatch, module, responses):
    seen = []

    def respond(argv, **kwargs):
        assert argv[:2] == ["gh", "api"] and len(argv) == 3
        assert kwargs["timeout"] == 30
        seen.append(argv[2])
        return subprocess.CompletedProcess(argv, 0, json.dumps(responses[argv[2]]), "")

    monkeypatch.setattr(module["subprocess"], "run", respond)
    return seen


@pytest.mark.parametrize("variables,code", [
    ([], 0),
    ([{"name": "CI_REAL_DEPLOY_UNATTENDED", "value": "false"}], 0),
    ([{"name": "CI_REAL_DEPLOY_UNATTENDED", "value": "true"}], 1),
], ids=["unset", "off", "on"])
def test_absent_unattended_environment_fails_only_after_opt_in(monkeypatch, variables, code):
    module = runpy.run_path(str(ROOT / "scripts/check-ci-deploy-gate.py"))
    seen = _respond(monkeypatch, module, {
        f"{BASE}/ci-real-deploy": REVIEWERS,
        f"{BASE}?per_page=30": {"total_count": 1, "environments": [{"name": "ci-real-deploy"}]},
        VARIABLES: {"total_count": len(variables), "variables": variables},
    })
    assert module["main"]() == code
    assert seen == [f"{BASE}/ci-real-deploy", f"{BASE}?per_page=30", VARIABLES]


MAIN = {"name": "main", "type": "branch"}


@pytest.mark.parametrize("policy,entries,code", [
    ({"protected_branches": False, "custom_branch_policies": True}, [MAIN], 0),
    (None, [], 1),
    ({"protected_branches": True, "custom_branch_policies": False}, [], 1),
    ({"protected_branches": False, "custom_branch_policies": True}, [], 1),
    ({"protected_branches": False, "custom_branch_policies": True}, [{"name": "main", "type": "tag"}], 1),
    ({"protected_branches": False, "custom_branch_policies": True},
     [MAIN, {"name": "refs/pull/*/merge", "type": "branch"}], 1),
], ids=["main-only", "unrestricted", "protected-branches", "empty", "tag", "pull-request-refs"])
def test_unattended_environment_must_accept_only_main(monkeypatch, policy, entries, code):
    module = runpy.run_path(str(ROOT / "scripts/check-ci-deploy-gate.py"))
    scheduled = f"{BASE}/ci-real-deploy-scheduled"
    _respond(monkeypatch, module, {
        f"{BASE}/ci-real-deploy": REVIEWERS,
        f"{BASE}?per_page=30": {"total_count": 2, "environments": [
            {"name": "ci-real-deploy"}, {"name": "ci-real-deploy-scheduled"}]},
        scheduled: {"deployment_branch_policy": policy},
        f"{scheduled}/deployment-branch-policies": {"total_count": len(entries), "branch_policies": entries},
    })
    assert module["main"]() == code


def test_incomplete_environment_listing_is_not_read_as_absence(monkeypatch):
    module = runpy.run_path(str(ROOT / "scripts/check-ci-deploy-gate.py"))
    _respond(monkeypatch, module, {
        f"{BASE}/ci-real-deploy": REVIEWERS,
        f"{BASE}?per_page=30": {"total_count": 2, "environments": [{"name": "ci-real-deploy"}]},
    })
    assert module["main"]() == 2

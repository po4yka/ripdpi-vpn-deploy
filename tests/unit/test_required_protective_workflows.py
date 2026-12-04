"""Protective workflow outcomes must reach the branch-required CI aggregate."""

import json
import os
from pathlib import Path
import re
import shutil
import subprocess

import pytest
import yaml


ROOT = Path(__file__).resolve().parents[2]
WORKFLOWS = ROOT / ".github/workflows"
PROTECTIVE = ("tf-policy", "image-scan", "contract-sync", "reproducible-build")


def _workflow(name):
    return yaml.safe_load((WORKFLOWS / f"{name}.yml").read_text())


@pytest.mark.parametrize(
    ("drift", "error"),
    [(None, None), ("changed", "contract drift"), ("orphan", "orphan vendored file")],
)
def test_contract_sync_distinguishes_client_fixture_from_drift(tmp_path, drift, error):
    deploy_contract = tmp_path / "contract"
    shutil.copytree(ROOT / "contract", deploy_contract)
    step = _workflow("contract-sync")["jobs"]["drift"]["steps"][-1]
    client = tmp_path / "client"
    client_contract = client / step["env"]["CLIENT_CONTRACT_DIR"]
    shutil.copytree(deploy_contract, client_contract)
    (client_contract / "client-import-bundle.golden.json").write_text("{}\n")
    if drift == "changed":
        (client_contract / "ripdpi-bundle.schema.json").write_text("{}\n")
    if drift == "orphan":
        (client_contract / "removed.schema.json").write_text("{}\n")

    subprocess.run(["git", "init", "--quiet", "-b", "main", str(client)], check=True)
    subprocess.run(["git", "-C", str(client), "add", "."], check=True)
    subprocess.run(
        ["git", "-C", str(client), "-c", "user.name=Test", "-c", "user.email=test@example.com",
         "-c", "commit.gpgsign=false", "commit", "--quiet", "-m", "Add client contracts"],
        check=True,
    )
    result = subprocess.run(
        ["bash", "-c", step["run"]], cwd=tmp_path,
        env={**os.environ, **step["env"], "CLIENT_REF": "refs/heads/main", "TMPDIR": str(tmp_path),
             "GIT_CONFIG_COUNT": "1", "GIT_CONFIG_KEY_0": f"url.{client.as_uri()}.insteadOf",
             "GIT_CONFIG_VALUE_0": "https://github.com/po4yka/RIPDPI.git"},
        capture_output=True, text=True, timeout=10,
    )
    assert "orphan vendored file::client vendors client-import-bundle.golden.json" not in result.stdout
    assert result.returncode == (1 if error else 0), result.stdout + result.stderr
    if error:
        assert f"::error title={error}::" in result.stdout


@pytest.mark.parametrize("workflow", PROTECTIVE)
def test_protective_workflow_is_selected_by_dependencies_and_required(workflow):
    ci = _workflow("ci")
    caller = ci["jobs"][workflow]
    assert caller["uses"] == f"./.github/workflows/{workflow}.yml"
    assert caller["needs"] == "selection"
    assert caller["if"] == "${{ fromJSON(needs.selection.outputs.checks)['" + workflow + "'] }}"
    assert "continue-on-error" not in caller
    assert "secrets" not in caller
    assert workflow in ci["jobs"]["required"]["needs"]
    # PyYAML treats the unquoted GitHub Actions `on` key as YAML 1.1 true.
    triggers = _workflow(workflow)[True]
    assert "workflow_call" in triggers
    assert "workflow_dispatch" in triggers
    assert "pull_request" not in triggers
    assert "push" not in triggers


@pytest.mark.parametrize("workflow", PROTECTIVE)
@pytest.mark.parametrize("outcome", ("failure", "cancelled", "skipped"))
def test_unsuccessful_protective_workflow_rejects_merge(workflow, outcome):
    gate = _workflow("ci")["jobs"]["required"]
    # Model the needs context emitted by Actions: only declared dependencies
    # reach the aggregate. An omitted protective result used to disappear here.
    outcomes = {name: "success" for name in gate["needs"]}
    outcomes[workflow] = outcome
    results = [outcomes[name] for name in gate["needs"]]
    assert _run_gate(gate, results).returncode != 0


def _run_gate(gate, results):
    step = gate["steps"][-1]
    assert step["env"]["NEEDS"] == "${{ toJSON(needs) }}"
    needs = {name: {"result": result} for name, result in zip(gate["needs"], results, strict=True)}
    needs["selection"]["outputs"] = {
        "checks": json.dumps({name: True for name in gate["needs"] if name != "selection"}),
    }
    return subprocess.run(
        ["bash", "--noprofile", "--norc", "-eo", "pipefail", "-c", step["run"]],
        cwd=ROOT, env={**os.environ, "NEEDS": json.dumps(needs)},
        capture_output=True, text=True, timeout=10,
    )


@pytest.mark.parametrize("job", ("python-validators", "gitleaks", "shellcheck", "task-contract"))
@pytest.mark.parametrize("outcome", ("failure", "cancelled", "skipped"))
def test_unsuccessful_always_run_jobs_reject_merge(job, outcome):
    gate = _workflow("ci")["jobs"]["required"]
    outcomes = {name: "success" for name in gate["needs"]}
    assert job in outcomes
    outcomes[job] = outcome
    assert _run_gate(gate, list(outcomes.values())).returncode != 0


def test_successful_ci_emits_the_existing_branch_required_context():
    ci = _workflow("ci")
    gate = ci["jobs"]["required"]
    assert gate["if"] == "always()"
    assert gate["name"] == "required checks"
    policy = json.loads((ROOT / '.github/repository-policy.json').read_text())
    assert 'required checks' in {c['context'] for c in policy['rulesets'][1]['rules'][0]['parameters']['required_status_checks']}
    assert set(gate["needs"]) == set(ci["jobs"]) - {"required"}
    assert _run_gate(gate, ["success"] * len(gate["needs"])).returncode == 0
    assert set(ci[True]) == {"push", "pull_request", "workflow_dispatch"}
    assert set(ci[True]["pull_request"]) == {"types"}  # No path filters can suppress the gate.


def test_security_events_write_is_scoped_to_the_image_scan_call():
    ci = _workflow("ci")
    assert ci["permissions"] == {"contents": "read"}
    assert ci["jobs"]["image-scan"]["permissions"] == {
        "contents": "read", "security-events": "write",
    }
    for name in set(PROTECTIVE) - {"image-scan"}:
        assert "permissions" not in ci["jobs"][name]


SELF_HOSTED_LANE = "real-vps-awg-nat.yml"
HOSTED_RUNNERS = {"ubuntu-24.04", "ubuntu-24.04-arm", "macos-15", "macos-15-intel"}


def _self_hosted_offenders(directory):
    """Workflows, other than the one dormant lane, that can select a runner GitHub does not host."""
    offenders = []
    for path in sorted(directory.glob("*.y*ml")):
        text = path.read_text()
        if path.name == SELF_HOSTED_LANE:
            continue
        runs_on = set(re.findall(r"^\s*runs-on:\s*(.*?)\s*$", text, re.M))
        runners = {
            value
            for found in re.findall(r"""["']?runner["']?\s*:\s*(\[[^\]]*\]|[^\s,}\]]+)""", text)
            for value in re.split(r"""[\s,\[\]"']+""", found) if value
        }
        # A matrix runner must come from literals in the file, not from a variable, an input or a job output.
        dynamic = "${{ matrix.runner }}" in runs_on and not runners
        if (runs_on - HOSTED_RUNNERS - {"${{ matrix.runner }}"} or runners - HOSTED_RUNNERS or dynamic
                or "self-hosted" in text or "ripdpi-awg-vps" in text):
            offenders.append(path.name)
    return offenders


def test_only_the_real_vps_lane_names_a_self_hosted_runner(tmp_path):
    lane = _workflow("real-vps-awg-nat")
    assert lane["jobs"]["awg-nat"]["runs-on"] == ["self-hosted", "linux", "ripdpi-awg-vps"]
    assert set(lane[True]) == {"workflow_dispatch"}
    assert _self_hosted_offenders(WORKFLOWS) == []

    (tmp_path / SELF_HOSTED_LANE).write_text((WORKFLOWS / SELF_HOSTED_LANE).read_text())
    cases = {
        "a-label.yml": "    runs-on: [self-hosted, linux, ripdpi-awg-vps]\n",
        "b-custom-label.yml": "    runs-on: [linux, another-runner]\n",
        "c-group.yml": "    runs-on:\n      group: private-runners\n",
        "d-matrix.yml": "    runs-on: ${{ matrix.runner }}\n    strategy:\n      matrix:\n        runner: [ubuntu-24.04, home-runner]\n",
        "e-json-matrix.yml": """    runs-on: ${{ matrix.runner }}\n      matrix: ${{ fromJSON('{"include":[{"runner":"home-runner"}]}') }}\n""",
        "f-dynamic-matrix.yml": "    runs-on: ${{ matrix.runner }}\n      matrix: ${{ fromJSON(vars.RUNNERS) }}\n",
        "hosted.yml": "    runs-on: ubuntu-24.04\n",
        "hosted-matrix.yml": "    runs-on: ${{ matrix.runner }}\n      matrix:\n        runner: [ubuntu-24.04, macos-15]\n",
    }
    for name, body in cases.items():
        (tmp_path / name).write_text("jobs:\n  job:\n" + body)
    assert _self_hosted_offenders(tmp_path) == sorted(set(cases) - {"hosted.yml", "hosted-matrix.yml"})


@pytest.mark.parametrize(
    "workflow", ["publish-molecule-debian13", "publish-molecule-ubuntu2404", "publish-observability-kuma"]
)
def test_image_publish_runs_on_push_only_for_main(workflow):
    triggers = _workflow(workflow)[True]
    assert set(triggers) == {"push", "workflow_dispatch"}
    assert triggers["push"]["branches"] == ["main"]
    assert "tags" not in triggers["push"] and "branches-ignore" not in triggers["push"]


@pytest.mark.parametrize(
    "workflow", ["publish-molecule-debian13", "publish-molecule-ubuntu2404", "publish-observability-kuma"]
)
def test_image_publish_scans_the_local_build_before_any_push(workflow):
    jobs = [job["steps"] for job in _workflow(workflow)["jobs"].values()
            if any(step.get("uses", "").startswith("aquasecurity/trivy-action@") for step in job["steps"])]
    assert len(jobs) == 1
    steps = jobs[0]
    scan = next(i for i, step in enumerate(steps) if step.get("uses", "").startswith("aquasecurity/trivy-action@"))
    builds = [(i, step["with"]) for i, step in enumerate(steps)
              if step.get("uses", "").startswith("docker/build-push-action@")]
    assert any(i < scan and options.get("load") is True and not options.get("push") for i, options in builds)
    assert [i for i, options in builds if options.get("push")]
    assert all(i > scan for i, options in builds if options.get("push"))
    assert "@" not in steps[scan]["with"]["image-ref"]
